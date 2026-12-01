"""Verified teachers group: all managed students, no nominal assignments."""
import importlib
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch


class TeacherApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = patch.dict(os.environ, {
            "CATALOGUE_SESSION_SECRET": "unit-test-only-session-key",
            "KEYCLOAK_ISSUER": "https://idp.invalid/realms/test",
            "CATALOGUE_ORIGIN": "https://catalogue.invalid", "USER_NAMESPACES": "{}"})
        cls.env.start()
        cls.controller = Mock()
        cls.controller.catalogue = {"vscode": {}}
        with patch("runtime.build_controller", return_value=cls.controller), patch("ssl.create_default_context"), patch("jwt.PyJWKClient"):
            sys.modules.pop("app", None)
            cls.module = importlib.import_module("app")
        cls.module.app.config.update(TESTING=True)

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        sys.modules.pop("app", None)

    def setUp(self):
        self.controller.reset_mock()
        self.controller.k8s.tenant_namespaces.return_value = ["student-alumno1", "student-alumno2"]
        self.controller.k8s.student_resources.return_value = [{"kind": "Pod", "name": "workstation"}]
        self.controller.list_workstations.side_effect = lambda user, scope: [{"user": user, "ide": "vscode", "status": "RUNNING"}]
        self.controller.operate.return_value = {"status": "RUNNING"}
        self.client = self.module.app.test_client()
        self.claims = {"preferred_username": "profesor1", "groups": ["apps-actaas", "teachers"]}
        self.decode = patch("app.jwt.decode", side_effect=lambda *a, **kw: self.claims)
        self.decode.start()
        self.addCleanup(self.decode.stop)
        self.module.keys.get_signing_key_from_jwt.return_value = SimpleNamespace(key="test-public-key")
        self.headers = {"Authorization": "Bearer unit-test-token", "Origin": "https://catalogue.invalid", "X-CSRF-Token": "test-csrf"}
        with self.client.session_transaction() as session:
            session["csrf"] = "test-csrf"

    def manage(self, student="alumno1", **kwargs):
        return self.client.post("/teacher/students/" + student + "/workstations/vscode",
                                json=kwargs or {"action": "delete"}, headers=self.headers)

    def test_links_are_absolute_and_logout_ends_keycloak_session(self):
        from urllib.parse import parse_qs, unquote, urlsplit
        self.claims = {"preferred_username": "alumno1", "groups": ["apps-actaas"]}
        self.controller.k8s.tenant_namespaces.return_value = []
        body = self.client.get("/", headers=self.headers).get_data(as_text=True)
        self.assertIn("href='https://158.42.104.51:30443/guacamole/'", body)
        self.assertIn("href='https://158.42.104.51:31444/'", body)
        self.assertNotIn("nip.io", body)
        self.assertNotIn("href='/guacamole/'", body)
        start = body.index("/oauth2/sign_out?rd=")
        rd = unquote(body[start + len("/oauth2/sign_out?rd="):body.index("'", start)])
        target = urlsplit(rd)
        self.assertEqual(target.scheme + "://" + target.netloc + target.path,
                         "https://idp.invalid/realms/test/protocol/openid-connect/logout")
        query = parse_qs(target.query)
        self.assertEqual(query["client_id"], ["actaas-web"])
        self.assertEqual(query["post_logout_redirect_uri"], ["https://catalogue.invalid/"])

    def test_student_cannot_claim_teacher_role_in_headers(self):
        self.claims = {"preferred_username": "alumno1", "groups": ["apps-actaas"]}
        self.headers["X-Auth-Request-Groups"] = "teachers"
        self.assertEqual(self.manage().status_code, 403)
        self.controller.operate.assert_not_called()
        self.controller.k8s.tenant_namespaces.assert_not_called()

    def test_any_teacher_manages_all_students_without_a_roster(self):
        for teacher in ["profesor1", "profesor2"]:
            self.claims["preferred_username"] = teacher
            for student in ["alumno1", "alumno2"]:
                self.assertEqual(self.manage(student, action="restart").status_code, 200)
                self.assertEqual(self.controller.operate.call_args.args[:4],
                                 ("restart", student, "vscode", "student-" + student))

    def test_username_profesor1_without_teachers_group_is_denied(self):
        self.claims["groups"] = ["apps-actaas", "profesor"]
        self.assertEqual(self.manage().status_code, 403)

    def test_removed_group_is_denied_on_next_request(self):
        self.assertEqual(self.manage().status_code, 200)
        self.claims["groups"] = ["apps-actaas"]
        self.controller.reset_mock()
        self.assertEqual(self.manage().status_code, 403)
        self.controller.operate.assert_not_called()

    def test_teacher_cannot_operate_unmanaged_or_infrastructure_scope(self):
        for student in ["unknown", "default", "actaas", "student-alumno1"]:
            self.assertEqual(self.manage(student).status_code, 403)
        self.controller.operate.assert_not_called()

    def test_teacher_lists_all_managed_students(self):
        response = self.client.get("/teacher/workstations", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual({row["user"] for row in response.json}, {"alumno1", "alumno2"})
        self.controller.list_workstations.assert_has_calls([
            call("alumno1", "student-alumno1"), call("alumno2", "student-alumno2")])

    def test_new_student_is_discovered_without_changing_a_roster(self):
        self.controller.k8s.tenant_namespaces.return_value.append("student-alumno3")
        self.assertEqual(self.manage("alumno3").status_code, 200)

    def test_teacher_delete_is_only_deployment_deletion(self):
        self.assertEqual(self.manage().status_code, 200)
        self.assertEqual(self.controller.operate.call_args.args[:4],
                         ("delete-deployment", "alumno1", "vscode", "student-alumno1"))

    def test_teacher_cannot_create_or_reconcile_workstations(self):
        for action in ["create", "reconcile", "delete-deployment", ["restart"]]:
            self.assertEqual(self.manage(action=action).status_code, 400)
        self.controller.operate.assert_not_called()

    def test_teacher_cannot_provision_through_personal_student_route(self):
        response = self.client.post("/workstations", json={"ide": "vscode"}, headers=self.headers)
        self.assertEqual(response.status_code, 403)
        self.controller.operate.assert_not_called()

    def test_teacher_lands_on_teacher_dashboard(self):
        response = self.client.get("/", headers=self.headers)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/teacher")

    def test_teacher_can_read_resource_summaries(self):
        response = self.client.get("/teacher/students/alumno2/resources", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.controller.k8s.student_resources.assert_called_once_with("alumno2", "student-alumno2")
        self.assertEqual(self.client.get("/teacher/students/default/resources", headers=self.headers).status_code, 403)

    def test_csrf_required_even_for_teacher(self):
        self.headers.pop("X-CSRF-Token")
        self.assertEqual(self.manage().status_code, 403)
        self.controller.operate.assert_not_called()

    def test_cross_origin_is_denied(self):
        self.headers["Origin"] = "https://attacker.invalid"
        self.assertEqual(self.manage().status_code, 403)

    def test_namespace_and_ownership_overrides_are_rejected(self):
        self.assertEqual(self.manage(action="delete", namespace="actaas").status_code, 400)
        self.assertEqual(self.client.get("/teacher/workstations?namespace=actaas", headers=self.headers).status_code, 400)
        self.controller.operate.assert_not_called()

    def test_dashboard_has_states_for_both_students_and_no_creation_controls(self):
        response = self.client.get("/teacher", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"/teacher/students/alumno1/workstations/vscode", response.data)
        self.assertIn(b"/teacher/students/alumno2/workstations/vscode", response.data)
        self.assertIn(b"vscode: RUNNING", response.data)
        self.assertIn(b"value=restart", response.data)
        self.assertNotIn(b"value=create", response.data)
        self.assertNotIn(b"value=reconcile", response.data)

    def test_absent_token_is_denied(self):
        self.assertEqual(self.client.get("/teacher").status_code, 401)

    def test_invalid_signed_token_is_denied(self):
        self.decode.stop()
        import jwt
        with patch("app.jwt.decode", side_effect=jwt.InvalidSignatureError):
            self.assertEqual(self.client.get("/teacher", headers=self.headers).status_code, 401)


if __name__ == "__main__":
    unittest.main()
