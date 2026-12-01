#!/usr/bin/env python3
"""Lleva el realm actaas al estado declarado (une configure-keycloak-upv.py, keycloak-https-clients.py y
keycloak-hardening.py). Idempotente; con --check no escribe nada. No imprime secretos.

Estado declarado:
  realm: sslRequired=external
  grupos: ACTAAS_KC_GROUPS (JSON; GROUPS es especial en bash y se pierde en macOS)
  federación LDAP: LDAP_PROVIDERS (JSON: name, users_dn, priority, groups) con LDAP_URL y LDAP_BIND_DN; contraseña de
    enlace en el Secret actaas/openldap-credentials (LDAP_BIND_PASSWORD); mappers fijos de grupo membership-<grupo>
  clientes con redirect URIs solo HTTPS y mapper groups: guacamole, jenkins, actaas-web, grafana, kubeapps (más la
    audiencia kubernetes en su ID token); gitea (lo crea
    exam-ci/scripts/setup-sso-keycloak-gitea.sh): solo se retiran redirect URIs que no sean HTTPS
  secretos de cliente iguales a los Secrets del clúster (core-admin, actaas-oidc, grafana-oidc)
Entorno: KUBECONFIG, KEYCLOAK_URL, ACTAAS_CA, PUBLIC_HOST, LDAP_URL, LDAP_BIND_DN, LDAP_PROVIDERS, ACTAAS_KC_GROUPS.
Salida: una línea por cambio y "cambios pendientes: N" (con --check) o "cambios aplicados: N"."""
import base64, json, os, ssl, subprocess, sys, urllib.error, urllib.parse, urllib.request

CHECK = "--check" in sys.argv
KC = os.environ["KEYCLOAK_URL"].rstrip("/")
CTX = ssl.create_default_context(cafile=os.path.expanduser(os.environ["ACTAAS_CA"]))
H = os.environ["PUBLIC_HOST"]
LDAP_URL, BIND_DN = os.environ["LDAP_URL"], os.environ["LDAP_BIND_DN"]
PROVIDERS, GROUPS = json.loads(os.environ["LDAP_PROVIDERS"]), json.loads(os.environ["ACTAAS_KC_GROUPS"])
REALM = "/admin/realms/actaas"
CHANGES = []
TOKEN = None
GROUPS_MAPPER = {"name": "groups", "protocol": "openid-connect", "protocolMapper": "oidc-group-membership-mapper",
                 "config": {"claim.name": "groups", "full.path": "false", "id.token.claim": "true",
                            "access.token.claim": "true", "userinfo.token.claim": "true"}}
# Kubeapps actúa ante la API con el ID token del profesor: la audiencia kubernetes lo hace válido en el apiserver.
AUD_K8S_MAPPER = {"name": "aud-kubernetes", "protocol": "openid-connect", "protocolMapper": "oidc-audience-mapper",
                  "config": {"included.client.audience": "kubernetes", "id.token.claim": "true", "access.token.claim": "true"}}
AUD_MAPPER = {"name": "aud-actaas-web", "protocol": "openid-connect", "protocolMapper": "oidc-audience-mapper",
              "config": {"included.client.audience": "actaas-web", "id.token.claim": "false", "access.token.claim": "true"}}


def secret(ns, name, key):
    out = subprocess.check_output(["kubectl", "-n", ns, "get", "secret", name, "-o", "jsonpath={.data." + key + "}"])
    return base64.b64decode(out).decode()


def call(method, path, data=None, form=None, ok404=False):
    headers, body = {}, None
    if TOKEN:
        headers["Authorization"] = "Bearer " + TOKEN
    if data is not None:
        body, headers["Content-Type"] = json.dumps(data).encode(), "application/json"
    if form is not None:
        body, headers["Content-Type"] = urllib.parse.urlencode(form).encode(), "application/x-www-form-urlencoded"
    try:
        with urllib.request.urlopen(urllib.request.Request(KC + path, body, headers, method=method),
                                    timeout=60, context=CTX) as r:
            raw = r.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as error:
        if ok404 and error.code in (400, 404):
            return False
        raise SystemExit(f"Keycloak {method} {path.split('?')[0]}: HTTP {error.code}") from None


def change(text, fn=None, *args):
    # KC_ONLY_PREFIX (opcional) limita la ejecución a los cambios de un cliente, p. ej. "kubeapps:".
    only = os.environ.get("KC_ONLY_PREFIX")
    if only and not text.startswith(only):
        print("omitido: " + text)
        return None
    CHANGES.append(text)
    print(("pendiente: " if CHECK else "cambio: ") + text)
    if not CHECK and fn:
        return fn(*args)


def client(cid):
    found = call("GET", REALM + "/clients?clientId=" + cid)
    return found[0] if found else None


def mappers(c, wanted):
    live = {m["name"]: m for m in call("GET", f"{REALM}/clients/{c['id']}/protocol-mappers/models")}
    for m in wanted:
        cur = live.get(m["name"])
        if not cur:
            change(f"{c['clientId']}: mapper {m['name']}", call, "POST",
                   f"{REALM}/clients/{c['id']}/protocol-mappers/models", m)
        elif cur["protocolMapper"] != m["protocolMapper"] or any(cur["config"].get(k) != v for k, v in m["config"].items()):
            new = dict(cur, config={**cur["config"], **m["config"]})
            change(f"{c['clientId']}: mapper {m['name']} (config)", call, "PUT",
                   f"{REALM}/clients/{c['id']}/protocol-mappers/models/{cur['id']}", new)


def ensure_client(spec, secret_value=None, extra_mappers=()):
    c = client(spec["clientId"])
    if not c:
        obj = dict(spec, protocolMappers=[GROUPS_MAPPER, *extra_mappers])
        if secret_value:
            obj["secret"] = secret_value
        change(f"{spec['clientId']}: crear cliente", call, "POST", REALM + "/clients", obj)
        return
    diffs = []
    for key in ("redirectUris", "webOrigins"):
        if sorted(c.get(key, [])) != sorted(spec[key]):
            diffs.append(key)
            c[key] = spec[key]
    for key in ("publicClient", "standardFlowEnabled", "rootUrl"):
        if key in spec and c.get(key) != spec[key]:
            diffs.append(key)
            c[key] = spec[key]
    attrs = c.setdefault("attributes", {})
    for key, val in spec.get("attributes", {}).items():
        if key == "post.logout.redirect.uris":
            uris = [u for u in attrs.get(key, "").split("##") if u]
            if set(uris) != set(val.split("##")):
                diffs.append(key)
                attrs[key] = val
        elif attrs.get(key) != val:
            diffs.append(key)
            attrs[key] = val
    if diffs:
        c.pop("protocolMappers", None)
        change(f"{spec['clientId']}: {', '.join(diffs)}", call, "PUT", f"{REALM}/clients/{c['id']}", c)
    if secret_value is not None:
        live = call("GET", f"{REALM}/clients/{c['id']}/client-secret")
        if (live or {}).get("value") != secret_value:
            c2 = client(spec["clientId"]) if not CHECK else c
            c2.pop("protocolMappers", None)
            change(f"{spec['clientId']}: secreto distinto del Secret del clúster",
                   call, "PUT", f"{REALM}/clients/{c2['id']}", dict(c2, secret=secret_value))
    mappers(client(spec["clientId"]) or c, [GROUPS_MAPPER, *extra_mappers])


def component(name, parent, ptype, pid, config, secret_keys=()):
    q = "?" + urllib.parse.urlencode({"parent": parent, "type": ptype})
    match = [x for x in call("GET", REALM + "/components" + q) if x["name"] == name]
    obj = {"name": name, "parentId": parent, "providerType": ptype, "providerId": pid,
           "config": {k: [str(v)] for k, v in config.items()}}
    if not match:
        change(f"componente {name}: crear", call, "POST", REALM + "/components", obj)
        if CHECK:
            return None, True
        return next(x["id"] for x in call("GET", REALM + "/components" + q) if x["name"] == name), True
    cur = match[0]
    diffs = [k for k, v in config.items() if k not in secret_keys and cur["config"].get(k, [None])[0] != str(v)]
    if diffs:
        new = dict(cur, config={**cur["config"], **{k: [str(config[k])] for k in diffs}})
        change(f"componente {name}: {', '.join(diffs)}", call, "PUT", f"{REALM}/components/{cur['id']}", new)
    return cur["id"], False


def ldap_bind_ok(provider_id):
    r = call("POST", REALM + "/testLDAPConnection", data={
        "action": "testAuthentication", "componentId": provider_id, "connectionUrl": LDAP_URL,
        "bindDn": BIND_DN, "bindCredential": "**********", "useTruststoreSpi": "always",
        "connectionTimeout": "", "startTls": "false", "authType": "simple"}, ok404=True)
    return r is not False


def main():
    global TOKEN
    TOKEN = call("POST", "/realms/master/protocol/openid-connect/token", form={
        "grant_type": "password", "client_id": "admin-cli", "username": "admin",
        "password": secret("default", "core-admin", "KEYCLOAK_ADMIN_PASSWORD")})["access_token"]
    realm = call("GET", REALM)
    if realm.get("sslRequired") != "external":
        change("realm sslRequired=external", call, "PUT", REALM, {"realm": "actaas", "sslRequired": "external"})
    live_groups = {g["name"] for g in call("GET", REALM + "/groups?max=200")}
    for g in GROUPS:
        if g not in live_groups:
            change(f"grupo {g}", call, "POST", REALM + "/groups", {"name": g})
    bind = secret("actaas", "openldap-credentials", "LDAP_BIND_PASSWORD")
    for p in PROVIDERS:
        cfg = {"enabled": "true", "priority": str(p["priority"]), "vendor": "other", "connectionUrl": LDAP_URL,
               "usersDn": p["users_dn"], "bindDn": BIND_DN, "bindCredential": bind, "authType": "simple",
               "editMode": "READ_ONLY", "importEnabled": "true", "syncRegistrations": "false",
               "usernameLDAPAttribute": "uid", "rdnLDAPAttribute": "uid", "uuidLDAPAttribute": "entryUUID",
               "userObjectClasses": "inetOrgPerson", "searchScope": "1", "pagination": "true",
               "connectionPooling": "true", "trustEmail": "true", "useTruststoreSpi": "always",
               "startTls": "false", "fullSyncPeriod": "-1", "changedSyncPeriod": "-1"}
        pid, created = component(p["name"], realm["id"], "org.keycloak.storage.UserStorageProvider", "ldap", cfg,
                                 secret_keys=("bindCredential",))
        if pid and not created and not ldap_bind_ok(pid):
            cur = call("GET", f"{REALM}/components/{pid}")
            cur["config"]["bindCredential"] = [bind]
            change(f"componente {p['name']}: contraseña de enlace", call, "PUT", f"{REALM}/components/{pid}", cur)
        if pid:
            for g in p["groups"]:
                component("membership-" + g, pid, "org.keycloak.storage.ldap.mappers.LDAPStorageMapper",
                          "hardcoded-ldap-group-mapper", {"group": "/" + g})
        if pid and created and not CHECK:
            r = call("POST", f"{REALM}/user-storage/{pid}/sync?action=triggerFullSync")
            print(f"{p['name']} sync: added={r.get('added')} failed={r.get('failed')}")
    guac, jk, cat, gf = (f"https://{H}:{port}" for port in (30443, 31444, 32443, 31445))
    ensure_client({"clientId": "guacamole", "redirectUris": [guac + "/guacamole", guac + "/guacamole/*"],
                   "webOrigins": [guac]})
    ensure_client({"clientId": "jenkins", "enabled": True, "publicClient": False,
                   "redirectUris": [jk + "/*"], "webOrigins": [jk]},
                  secret_value=secret("default", "core-admin", "JENKINS_CLIENT_SECRET"))
    ensure_client({"clientId": "actaas-web", "name": "ACTaaS catalogue", "enabled": True,
                   "protocol": "openid-connect", "publicClient": False, "clientAuthenticatorType": "client-secret",
                   "standardFlowEnabled": True, "implicitFlowEnabled": False, "directAccessGrantsEnabled": False,
                   "serviceAccountsEnabled": False, "frontchannelLogout": True,
                   "redirectUris": [cat + "/oauth2/callback"], "webOrigins": [cat],
                   "attributes": {"pkce.code.challenge.method": "S256", "post.logout.redirect.uris": cat + "/*"}},
                  secret_value=secret("actaas", "actaas-oidc", "client-secret"), extra_mappers=(AUD_MAPPER,))
    ensure_client({"clientId": "grafana", "name": "Grafana", "enabled": True, "protocol": "openid-connect",
                   "publicClient": False, "clientAuthenticatorType": "client-secret", "standardFlowEnabled": True,
                   "directAccessGrantsEnabled": False, "implicitFlowEnabled": False, "serviceAccountsEnabled": False,
                   "redirectUris": [gf + "/login/generic_oauth"], "webOrigins": [gf], "rootUrl": gf + "/",
                   "attributes": {"pkce.code.challenge.method": "S256", "post.logout.redirect.uris": gf + "/*"}},
                  secret_value=secret("monitoring", "grafana-oidc", "client-secret"))
    # Kubeapps (charts de Victoria López Servera): solo si existe su Secret (rol actaas_kubeapps).
    ka = f"https://{H}:31448"
    try:
        ka_secret = secret("kubeapps", "kubeapps-oidc", "client-secret")
    except subprocess.CalledProcessError:
        ka_secret = None
    if ka_secret:
        ensure_client({"clientId": "kubeapps", "name": "Kubeapps", "enabled": True, "protocol": "openid-connect",
                       "publicClient": False, "clientAuthenticatorType": "client-secret", "standardFlowEnabled": True,
                       "directAccessGrantsEnabled": False, "implicitFlowEnabled": False,
                       "serviceAccountsEnabled": False, "frontchannelLogout": True,
                       "redirectUris": [ka + "/oauth2/callback"], "webOrigins": [ka],
                       "attributes": {"pkce.code.challenge.method": "S256", "post.logout.redirect.uris": ka + "/*"}},
                      secret_value=ka_secret, extra_mappers=(AUD_K8S_MAPPER,))
    # OIDC del apiserver (manifests/auth/oidc-upv): kubelogin (público, PKCE) y Dashboard tras oauth2-proxy (31449).
    ensure_client({"clientId": "kubernetes", "name": "Kubernetes (kubelogin)", "enabled": True,
                   "protocol": "openid-connect", "publicClient": True, "standardFlowEnabled": True,
                   "directAccessGrantsEnabled": False, "implicitFlowEnabled": False, "serviceAccountsEnabled": False,
                   "redirectUris": ["http://localhost:8000", "http://localhost:18000"], "webOrigins": [],
                   "attributes": {"pkce.code.challenge.method": "S256"}})
    kd = f"https://{H}:31449"
    try:
        kd_secret = secret("kubernetes-dashboard", "oauth2-proxy-dashboard", "client-secret")
    except subprocess.CalledProcessError:
        kd_secret = None
    if kd_secret:
        ensure_client({"clientId": "kubernetes-dashboard", "name": "Kubernetes Dashboard", "enabled": True,
                       "protocol": "openid-connect", "publicClient": False, "clientAuthenticatorType": "client-secret",
                       "standardFlowEnabled": True, "directAccessGrantsEnabled": False, "implicitFlowEnabled": False,
                       "serviceAccountsEnabled": False, "frontchannelLogout": True,
                       "redirectUris": [kd + "/oauth2/callback"], "webOrigins": [kd],
                       "attributes": {"pkce.code.challenge.method": "S256", "post.logout.redirect.uris": kd + "/*"}},
                      secret_value=kd_secret)
    gt = client("gitea")
    if gt:
        bad = [u for u in gt.get("redirectUris", []) if not u.startswith("https://")]
        if bad:
            gt["redirectUris"] = [u for u in gt["redirectUris"] if u.startswith("https://")]
            gt.pop("protocolMappers", None)
            change("gitea: retirar redirect URIs no HTTPS", call, "PUT", f"{REALM}/clients/{gt['id']}", gt)
    print(("cambios pendientes: " if CHECK else "cambios aplicados: ") + str(len(CHANGES)))


if __name__ == "__main__":
    main()
