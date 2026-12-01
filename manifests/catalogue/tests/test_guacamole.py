import unittest
from unittest.mock import Mock

import requests

from services.guacamole import Guacamole, GuacamoleError


class GuacamoleTests(unittest.TestCase):
    def setUp(self):
        self.guac = Guacamole("http://guacamole/api", "provisioner", "test-secret")

    def test_connection_from_other_namespace_is_never_updated(self):
        self.guac.list_connections = Mock(return_value={"7": {"name": "alumno1-vscode", "identifier": "7", "protocol": "rdp"}})
        self.guac.call = Mock(return_value={"hostname": "workstation-alumno1-vscode.other.svc.cluster.local"})
        with self.assertRaises(GuacamoleError):
            self.guac.create_connection("alumno1-vscode", {"hostname": "workstation-alumno1-vscode.student-alumno1.svc.cluster.local"})
        self.assertEqual(self.guac.call.call_count, 1)

    def test_authorization_record_has_no_password(self):
        self.guac.call = Mock(side_effect=[None, None])
        self.guac.ensure_user("alumno1")
        payload = self.guac.call.call_args.args[2]
        self.assertIsNone(payload["password"])

    def test_existing_oidc_authorization_record_is_reused(self):
        self.guac.call = Mock(return_value={"username": "alumno1"})
        self.guac.ensure_user("alumno1")
        self.guac.call.assert_called_once_with("GET", "/users/alumno1")

    def test_token_bearing_request_error_is_sanitized(self):
        self.guac.session.request = Mock(side_effect=requests.ConnectionError("url?token=secret-token"))
        with self.assertRaises(GuacamoleError) as caught:
            self.guac.call("GET", "/connections")
        self.assertNotIn("secret-token", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
