"""Exam repositories in Gitea for each student (exam-ci, submission by branch).

When the catalogue provisions a student workstation it makes sure that, for every active exam, the student has a
Gitea account bound to the LDAP source and a private repository <org>/<exam>-<user> generated from the template
<org>/exam-<exam>-template, with write access for that student only. The organisation webhook already sends
pushes to the "entrega" branch to Jenkins. Idempotent. The API token is never logged or returned."""
import base64
import logging
import os
import re
import time

import requests

logger = logging.getLogger("actaas.gitea")
NAME = re.compile(r"[a-z][a-z0-9-]{0,39}")
EXAM = re.compile(r"[a-z0-9]{1,30}")
PLACEHOLDER = "CAMBIAR_POR_TU_USUARIO"


class GiteaError(RuntimeError):
    pass


class Gitea:
    def __init__(self, url, token, org="examenes", exams=(), source_id=1, email_domain="actaas.local",
                 timeout=15, session=None):
        if not all(EXAM.fullmatch(e) for e in exams):
            raise ValueError("Invalid exam identifier in GITEA_EXAMS")
        self.url, self.token, self.org, self.exams = url.rstrip("/"), token, org, list(exams)
        self.source_id, self.email_domain, self.timeout = source_id, email_domain, timeout
        self.session = session or requests.Session()

    @classmethod
    def from_env(cls):
        url, token = os.getenv("GITEA_API", ""), os.getenv("GITEA_TOKEN", "")
        exams = [e for e in re.split(r"[\s,]+", os.getenv("GITEA_EXAMS", "")) if e]
        if not (url and token and exams):
            return None
        return cls(url, token, os.getenv("GITEA_ORG", "examenes"), exams,
                   int(os.getenv("GITEA_LDAP_SOURCE_ID", "1")), os.getenv("GITEA_EMAIL_DOMAIN", "actaas.local"),
                   int(os.getenv("GITEA_TIMEOUT", "15")))

    def call(self, method, path, expected, **kwargs):
        try:
            response = self.session.request(method, self.url + path, timeout=self.timeout,
                                            headers={"Authorization": "token " + self.token,
                                                     "Accept": "application/json"}, **kwargs)
        except requests.RequestException as error:
            raise GiteaError("Gitea unreachable: " + type(error).__name__) from None
        if response.status_code not in expected:
            raise GiteaError("Gitea %s %s returned HTTP %s" % (method, path.split("?")[0], response.status_code))
        return response

    def ensure_user(self, user):
        if self.call("GET", "/users/" + user, (200, 404)).status_code == 200:
            return "present"
        # Same account as the setup script: LDAP login, no own repositories or organisations.
        self.call("POST", "/admin/users", (201,), json={
            "username": user, "login_name": user, "source_id": self.source_id,
            "email": user + "@" + self.email_domain, "must_change_password": False, "visibility": "private"})
        self.call("PATCH", "/admin/users/" + user, (200,), json={
            "login_name": user, "source_id": self.source_id, "max_repo_creation": 0,
            "allow_create_organization": False})
        return "created"

    def ensure_repository(self, exam, user):
        name = exam + "-" + user
        path = "/repos/%s/%s" % (self.org, name)
        result = "present"
        if self.call("GET", path, (200, 404)).status_code == 404:
            self.call("POST", "/repos/%s/exam-%s-template/generate" % (self.org, exam), (201,), json={
                "owner": self.org, "name": name, "private": True, "git_content": True,
                "description": "Examen %s de %s (entrega: rama entrega)" % (exam, user)})
            result = "created"
            self.set_student(path, user)
        self.call("PUT", path + "/collaborators/" + user, (204,), json={"permission": "write"})
        return result

    def set_student(self, path, user):
        """Write the student's user name in exam.yaml of a freshly generated repository."""
        for _ in range(10):
            response = self.call("GET", path + "/contents/exam.yaml?ref=main", (200, 404))
            if response.status_code == 200:
                break
            time.sleep(1)
        else:
            raise GiteaError("Generated repository has no exam.yaml")
        meta = response.json()
        text = base64.b64decode(meta["content"]).decode("utf-8")
        if PLACEHOLDER not in text:
            return
        content = base64.b64encode(text.replace(PLACEHOLDER, user).encode("utf-8")).decode("ascii")
        self.call("PUT", path + "/contents/exam.yaml", (200, 201), json={
            "content": content, "sha": meta["sha"], "branch": "main",
            "message": "exam.yaml: student " + user + " (alta desde el catálogo)"})

    def ensure_student(self, user):
        if not NAME.fullmatch(user) or user.endswith("-"):
            raise ValueError("Invalid student identity")
        summary = {"user": self.ensure_user(user), "repositories": {}}
        for exam in self.exams:
            summary["repositories"][self.org + "/" + exam + "-" + user] = self.ensure_repository(exam, user)
        return summary
