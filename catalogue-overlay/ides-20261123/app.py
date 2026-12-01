"""Existing Flask catalogue, with one provisioning controller and verified OIDC ownership."""
import hmac
import html
import json
import os
import re
import secrets
import ssl
import uuid
from urllib.parse import quote, urlencode

import jwt
from flask import Flask, abort, g, jsonify, redirect, request, session

from runtime import build_controller, namespace
from services.metrics import exposition
from prometheus_client import CONTENT_TYPE_LATEST

app = Flask(__name__)
app.secret_key = os.environ["CATALOGUE_SESSION_SECRET"]
app.config.update(SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Lax", MAX_CONTENT_LENGTH=4096)
ISSUER = os.environ["KEYCLOAK_ISSUER"]
AUDIENCE = os.getenv("KEYCLOAK_CLIENT_ID", "actaas-web")
ORIGIN = os.environ["CATALOGUE_ORIGIN"]
# Absolute public links (H9): the catalogue is served on its own port behind oauth2-proxy.
GUACAMOLE_URL = os.getenv("GUACAMOLE_URL", "https://158.42.104.51:30443/guacamole/")
JENKINS_URL = os.getenv("JENKINS_URL", "https://158.42.104.51:31444/")
# H2: clear the oauth2-proxy cookie, then end the Keycloak SSO session (RP-initiated logout).
KEYCLOAK_LOGOUT = (ISSUER + "/protocol/openid-connect/logout?"
                   + urlencode({"client_id": AUDIENCE, "post_logout_redirect_uri": ORIGIN + "/"}))
SIGN_OUT_URL = "/oauth2/sign_out?rd=" + quote(KEYCLOAK_LOGOUT, safe="")


def links():
    return ("<p><a href='" + html.escape(GUACAMOLE_URL) + "'>Open Guacamole</a> · "
            "<a href='" + html.escape(JENKINS_URL) + "'>Jenkins</a> · "
            "<a href='" + html.escape(SIGN_OUT_URL) + "'>Sign out of ACTaaS</a></p>")
keys = jwt.PyJWKClient(ISSUER + "/protocol/openid-connect/certs",
                      ssl_context=ssl.create_default_context(cafile="/ca/ca.crt"))
controller = build_controller()


def identity():
    authorization = request.headers.get("Authorization", "")
    if not authorization.startswith("Bearer "):
        abort(401)
    try:
        token = authorization[7:]
        claims = jwt.decode(token, keys.get_signing_key_from_jwt(token).key,
                            algorithms=["RS256"], audience=AUDIENCE, issuer=ISSUER,
                            options={"require": ["exp", "iat", "sub", "preferred_username", "groups"]})
    except jwt.PyJWTError:
        abort(401)
    user = claims["preferred_username"]
    if not isinstance(user, str) or not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", user) or user.endswith("-"):
        abort(403)
    if (not isinstance(claims["groups"], list) or not all(isinstance(group, str) for group in claims["groups"])
            or "apps-actaas" not in claims["groups"]):
        abort(403)
    g.groups = claims["groups"]
    try:
        return user, namespace(user)
    except ValueError:
        abort(403, "Invalid tenant namespace configuration")


def csrf(value):
    if (request.headers.get("Origin") != ORIGIN or not isinstance(value, str) or
            not session.get("csrf") or not hmac.compare_digest(session["csrf"].encode(), value.encode())):
        abort(403, "Invalid request origin or CSRF token")


def ide_check(ide):
    if ide not in controller.catalogue or request.args:
        abort(400, "Invalid IDE or ownership parameters")


def result(operation, user, ide, scope):
    request_id = str(uuid.uuid4())
    app.logger.info(json.dumps({"event": "workstation_request", "actor": getattr(g, "actor", user),
        "target": user, "operation": operation, "ide": ide, "namespace": scope, "request_id": request_id}))
    state = controller.operate(operation, user, ide, scope, request_id)
    code = 502 if state["status"] == "ERROR" else 201 if operation == "create" else 200
    response = jsonify(state)
    response.headers["X-Request-ID"] = request_id
    return response, code


@app.get("/healthz")
def health():
    return "ok"


@app.get("/metrics")
def metrics():
    scopes = controller.k8s.tenant_namespaces()
    return app.response_class(exposition(controller.k8s, scopes, controller.catalogue), mimetype=CONTENT_TYPE_LATEST)


@app.get("/")
def catalogue():
    user, scope = identity()
    if "teachers" in g.groups:
        return redirect("/teacher")
    session.setdefault("csrf", secrets.token_urlsafe(32))
    return ("<!doctype html><html lang=en><meta charset=utf-8><title>ACTaaS catalogue</title>"
            "<h1>ACTaaS catalogue</h1><p>Signed in as <strong>" + html.escape(user) + "</strong></p>"
            "<p>Personal home: home-" + html.escape(user) + " · Namespace: " + html.escape(scope) + "</p>"
            "<ul>" + ide_forms(session["csrf"]) + "</ul>"
            "<p><a href=/workstations>My workstations</a> · <a href=/api/me>VS Code status</a></p>" + links() + "</html>")


def ide_forms(token):
    # One form per IDE in catalogue.json; ownership stays server-side (only csrf, ide and action are posted).
    rows = []
    for ide, meta in controller.catalogue.items():
        rows.append("<li><strong>" + html.escape(meta.get("name", ide)) + "</strong>: "
                    + html.escape(meta.get("description", "")) + " "
                    "<form method=post action=/workstations style='display:inline'>"
                    "<input type=hidden name=csrf value='" + token + "'>"
                    "<input type=hidden name=ide value='" + html.escape(ide) + "'>"
                    "<button name=action value=deploy>Deploy</button> "
                    "<button name=action value=destroy>Remove (keep home)</button></form></li>")
    return "".join(rows)


@app.get("/api/me")
def me():
    user, scope = identity()
    if request.args:
        abort(400, "Ownership parameters are not accepted")
    return jsonify(controller.get_workstation(user, "vscode", scope))


@app.get("/workstations")
def list_workstations():
    user, scope = identity()
    if request.args:
        abort(400)
    return jsonify(controller.list_workstations(user, scope))


@app.get("/workstations/<ide>")
def get_workstation(ide):
    user, scope = identity()
    ide_check(ide)
    state = controller.get_workstation(user, ide, scope)
    return jsonify(state), 502 if state["status"] == "ERROR" else 200


@app.post("/workstations")
def workstation():
    user, scope = student_identity()
    if request.args:
        abort(400)
    if request.is_json:
        body = request.get_json()
        if not isinstance(body, dict) or set(body) != {"ide"} or not isinstance(body["ide"], str):
            abort(400, "Only IDE is accepted; ownership is server-side")
        csrf(request.headers.get("X-CSRF-Token"))
        ide, operation = body["ide"], "create"
    else:
        if set(request.form) != {"csrf", "ide", "action"}:
            abort(400, "Only IDE, action and CSRF are accepted; ownership is server-side")
        csrf(request.form["csrf"])
        ide = request.form["ide"]
        operation = {"deploy": "create", "destroy": "delete"}.get(request.form["action"])
        if not operation:
            abort(400)
    ide_check(ide)
    return result(operation, user, ide, scope)


@app.delete("/workstations/<ide>")
def delete_workstation(ide):
    user, scope = student_identity()
    ide_check(ide)
    if request.get_data():
        abort(400)
    csrf(request.headers.get("X-CSRF-Token"))
    return result("delete", user, ide, scope)


@app.post("/workstations/<ide>/reconcile")
def reconcile_workstation(ide):
    user, scope = student_identity()
    ide_check(ide)
    if request.get_data():
        abort(400)
    csrf(request.headers.get("X-CSRF-Token"))
    return result("reconcile", user, ide, scope)


def student_identity():
    user, scope = identity()
    if "teachers" in g.groups:
        abort(403, "Teachers manage existing student Deployments through /teacher")
    return user, scope


def teacher_students():
    teacher, _ = identity()
    # The verified OIDC group is the authorization boundary. No named roster,
    # profesor1 exception or alternate Jenkins 'profesor' group grants access.
    if "teachers" not in g.groups:
        abort(403)
    g.actor = teacher
    return sorted(scope.removeprefix("student-") for scope in controller.k8s.tenant_namespaces())


@app.get("/teacher")
def teacher_dashboard():
    students = teacher_students()
    if request.args:
        abort(400)
    session.setdefault("csrf", secrets.token_urlsafe(32))
    parts = ["<!doctype html><html lang=en><meta charset=utf-8><title>ACTaaS teaching</title>",
             "<h1>All students</h1><p><a href='/teacher/workstations'>Workstation status (JSON)</a></p>"]
    for student in students:
        parts.append("<h2>" + html.escape(student) + "</h2><p><a href='/teacher/students/" + student
                     + "/resources'>Pods, Services, PVCs and Deployments</a></p>")
        states = {state.get("ide"): state for state in controller.list_workstations(student, namespace(student))}
        for ide in controller.catalogue:
            status = str(states.get(ide, {}).get("status", "UNKNOWN"))
            parts.append("<p>" + html.escape(ide) + ": " + html.escape(status) + "</p>")
            path = "/teacher/students/" + student + "/workstations/" + ide
            parts.append("<form method=post action='" + html.escape(path) + "'>"
                         "<input type=hidden name=csrf value='" + session["csrf"] + "'>"
                         + html.escape(ide) + " <button name=action value=restart>Restart Deployment</button> "
                         "<button name=action value=delete>Delete Deployment (keep home)</button></form>")
    parts.append("<p>Access is granted by the teachers group. No courses or per-teacher assignments.</p>"
                 + links() + "</html>")
    return "".join(parts)


@app.get("/teacher/workstations")
def teacher_workstations():
    students = teacher_students()
    if request.args:
        abort(400)
    return jsonify([state for student in students
                    for state in controller.list_workstations(student, namespace(student))])


@app.post("/teacher/students/<student>/workstations/<ide>")
def teacher_manage(student, ide):
    students = teacher_students()
    # Require a discovered, owned student namespace, never infrastructure.
    if student not in students:
        abort(403)
    ide_check(ide)
    if request.is_json:
        body = request.get_json()
        if not isinstance(body, dict) or set(body) != {"action"}:
            abort(400)
        csrf(request.headers.get("X-CSRF-Token"))
        action = body["action"]
    else:
        if set(request.form) != {"action", "csrf"}:
            abort(400)
        csrf(request.form["csrf"])
        action = request.form["action"]
    if not isinstance(action, str) or action not in {"restart", "delete"}:
        abort(400)
    operation = "delete-deployment" if action == "delete" else "restart"
    return result(operation, student, ide, namespace(student))


@app.get("/teacher/students/<student>/resources")
def teacher_resources(student):
    students = teacher_students()
    if student not in students:
        abort(403)
    if request.args:
        abort(400)
    return jsonify(controller.k8s.student_resources(student, namespace(student)))
