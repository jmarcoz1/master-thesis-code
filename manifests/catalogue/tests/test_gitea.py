import base64
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from services.gitea import Gitea, GiteaError  # noqa: E402


class Response:
    def __init__(self, status, body=None):
        self.status_code, self.body = status, body

    def json(self):
        return self.body


class FakeGitea:
    """Minimal in-memory Gitea API: users, repositories, template generation, contents and collaborators."""
    def __init__(self, users=(), repos=()):
        self.users, self.repos, self.calls = set(users), dict.fromkeys(repos, "student: alumno0\\n"), []
        self.repos["examenes/exam-fibonacci-template"] = "exam: fibonacci\\nstudent: CAMBIAR_POR_TU_USUARIO\\n"
        self.collaborators, self.patched = set(), {}

    def request(self, method, url, timeout, headers, json=None):
        path = url.split("/api/v1", 1)[1]
        self.calls.append((method, path.split("?")[0]))
        assert headers["Authorization"] == "token t0ken"
        parts = path.split("?")[0].strip("/").split("/")
        if method == "GET" and parts[0] == "users":
            return Response(200 if parts[1] in self.users else 404)
        if method == "POST" and parts[:2] == ["admin", "users"]:
            assert json["source_id"] == 1 and json["login_name"] == json["username"]
            self.users.add(json["username"]); return Response(201)
        if method == "PATCH" and parts[:2] == ["admin", "users"]:
            self.patched[parts[2]] = json; return Response(200)
        if parts[0] == "repos":
            full = parts[1] + "/" + parts[2]
            if method == "GET" and len(parts) == 3:
                return Response(200 if full in self.repos else 404)
            if method == "POST" and parts[3] == "generate":
                self.repos[json["owner"] + "/" + json["name"]] = self.repos[full]; return Response(201)
            if parts[3] == "contents" and method == "GET":
                return Response(200, {"sha": "abc", "content": base64.b64encode(self.repos[full].encode()).decode()})
            if parts[3] == "contents" and method == "PUT":
                assert json["sha"] == "abc"
                self.repos[full] = base64.b64decode(json["content"]).decode(); return Response(200)
            if parts[3] == "collaborators" and method == "PUT":
                assert json == {"permission": "write"}
                self.collaborators.add((full, parts[4])); return Response(204)
        return Response(500)


class GiteaTests(unittest.TestCase):
    def client(self, fake):
        return Gitea("http://gitea:3000/api/v1", "t0ken", exams=["fibonacci"], session=fake)

    def test_new_student_gets_account_repository_and_write_access(self):
        fake = FakeGitea()
        summary = self.client(fake).ensure_student("alumno4")
        self.assertEqual(summary, {"user": "created", "repositories": {"examenes/fibonacci-alumno4": "created"}})
        self.assertIn("student: alumno4", fake.repos["examenes/fibonacci-alumno4"])
        self.assertEqual(fake.patched["alumno4"]["max_repo_creation"], 0)
        self.assertIn(("examenes/fibonacci-alumno4", "alumno4"), fake.collaborators)

    def test_existing_student_is_left_as_is(self):
        fake = FakeGitea(users=["alumno1"], repos=["examenes/fibonacci-alumno1"])
        summary = self.client(fake).ensure_student("alumno1")
        self.assertEqual(summary, {"user": "present", "repositories": {"examenes/fibonacci-alumno1": "present"}})
        self.assertNotIn(("POST", "/admin/users"), fake.calls)
        self.assertEqual(fake.patched, {})
        self.assertEqual(fake.repos["examenes/fibonacci-alumno1"], "student: alumno0\\n")

    def test_errors_and_invalid_names(self):
        with self.assertRaises(ValueError):
            self.client(FakeGitea()).ensure_student("../x")
        with self.assertRaises(ValueError):
            Gitea("http://g", "t", exams=["fib-onacci"])
        broken = FakeGitea()
        broken.request = lambda *a, **k: Response(500)
        with self.assertRaises(GiteaError):
            self.client(broken).ensure_student("alumno4")

    def test_from_env_disabled_without_token(self):
        os.environ.pop("GITEA_TOKEN", None)
        self.assertIsNone(Gitea.from_env())


if __name__ == "__main__":
    unittest.main()
