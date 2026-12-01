"""Guacamole 1.5.5 REST management API; never write directly to MySQL."""
from urllib.parse import quote

import requests


class GuacamoleError(RuntimeError):
    pass


class Guacamole:
    def __init__(self, base, username, password, timeout=30):
        self.base = base.rstrip("/")
        self.username, self.password, self.timeout = username, password, timeout
        self.session = requests.Session()
        self.session.trust_env = False
        self.token = None
        self.source = "mysql"

    def _request(self, method, path, **kwargs):
        try:
            response = self.session.request(method, self.base + path, timeout=self.timeout, **kwargs)
        except requests.RequestException:
            # requests exceptions contain token-bearing URLs. Do not propagate them.
            raise GuacamoleError("Guacamole API unavailable") from None
        if response.status_code == 404:
            return None
        if not response.ok:
            raise GuacamoleError(f"Guacamole API rejected {method}: HTTP {response.status_code}")
        return response.json() if response.content else None

    def authenticate(self):
        result = self._request("POST", "/tokens", data={"username": self.username, "password": self.password})
        if not result or self.source not in result.get("availableDataSources", []):
            raise GuacamoleError("Guacamole MySQL authorization source unavailable")
        self.token = result["authToken"]

    def __enter__(self):
        self.authenticate()
        return self

    def __exit__(self, *_):
        try:
            if self.token:
                self._request("DELETE", "/tokens/" + quote(self.token, safe=""))
        except GuacamoleError:
            pass  # Token expiry/revocation failure cannot mask a lifecycle result.
        finally:
            self.session.close()

    def call(self, method, path, data=None):
        return self._request(method, "/session/data/" + self.source + path,
                             params={"token": self.token}, json=data)

    def list_connections(self):
        return self.call("GET", "/connections") or {}

    def get_connection(self, name, hostname):
        matches = [c for c in self.list_connections().values() if c["name"] == name]
        if len(matches) > 1:
            raise GuacamoleError("Duplicate workstation connections require operator repair")
        if not matches:
            return None
        connection = matches[0]
        params = self.call("GET", "/connections/" + connection["identifier"] + "/parameters")
        if connection["protocol"] != "rdp" or not params or params.get("hostname") != hostname:
            raise GuacamoleError("Connection ownership/namespace mismatch")
        return connection

    def create_connection(self, name, parameters):
        current = self.get_connection(name, parameters["hostname"])
        body = {"parentIdentifier": "ROOT", "name": name, "protocol": "rdp",
                "parameters": parameters, "attributes": {}}
        if current:
            identifier = current["identifier"]
            self.call("PUT", "/connections/" + identifier, body)
        else:
            identifier = self.call("POST", "/connections", body)["identifier"]
        return identifier

    def ensure_user(self, user):
        path = "/users/" + quote(user, safe="")
        if self.call("GET", path) is None:
            # JDBC ModeledUser.setPassword(null) generates an unknowable random hash.
            # The row authorizes the same OIDC identity, with no usable local password.
            self.call("POST", "/users", {"username": user, "password": None, "attributes": {}})

    def assign_connection(self, user, identifier):
        self.ensure_user(user)
        self.call("PATCH", "/users/" + quote(user, safe="") + "/permissions", [
            {"op": "add", "path": "/connectionPermissions/" + identifier, "value": "READ"}])

    def has_permission(self, user, identifier):
        permissions = self.call("GET", "/users/" + quote(user, safe="") + "/permissions") or {}
        return "READ" in permissions.get("connectionPermissions", {}).get(identifier, [])

    def remove_permission(self, user, identifier):
        if self.has_permission(user, identifier):
            self.call("PATCH", "/users/" + quote(user, safe="") + "/permissions", [
                {"op": "remove", "path": "/connectionPermissions/" + identifier, "value": "READ"}])

    def delete_connection(self, name, hostname):
        current = self.get_connection(name, hostname)
        if current:
            self.call("DELETE", "/connections/" + current["identifier"])
