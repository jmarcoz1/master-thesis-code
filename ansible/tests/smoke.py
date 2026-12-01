#!/usr/bin/env python3
"""Pruebas de humo de un despliegue de ACTaaS hecho con Ansible (pensadas para el clúster de prueba de Minikube).
No imprime contraseñas, tokens, códigos ni cookies: solo estados, rutas y nombres.
Entorno: PUBLIC_HOST, ACTAAS_CA (CA del despliegue), ACTAAS_CREDENTIALS_FILE (contraseñas de alumno1 y profesor1).
Uso: smoke.py [oidc|workstation|gitea|grafana|prometheus|all]"""
import html, http.cookiejar, json, os, re, ssl, sys, time, urllib.error, urllib.parse, urllib.request

H = os.environ["PUBLIC_HOST"]
P = "https://" + H
CTX = ssl.create_default_context(cafile=os.path.expanduser(os.environ["ACTAAS_CA"]))
CRED = os.path.expanduser(os.environ["ACTAAS_CREDENTIALS_FILE"])
RESULTS = []


def password(user):
    key = user.upper() + "_PASSWORD="
    for line in open(CRED):
        if line.startswith(key):
            return line.strip()[len(key):]
    raise SystemExit("sin credencial para " + user)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def session():
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=CTX),
                                       urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), NoRedirect)


def req(op, url, data=None, headers=None, method=None, timeout=60):
    body = urllib.parse.urlencode(data).encode() if isinstance(data, dict) else data
    try:
        r = op.open(urllib.request.Request(url, body, headers or {}, method=method), timeout=timeout)
        return r.status, r.headers, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode("utf-8", "replace")


def follow(op, url, stop=lambda u: False, limit=12):
    for _ in range(limit):
        if stop(url):
            return url, None
        st, h, body = req(op, url)
        if st not in (301, 302, 303, 307, 308):
            return url, (st, body)
        url = urllib.parse.urljoin(url, h["Location"])
    raise SystemExit("demasiadas redirecciones")


def kc_login(op, url, user):
    st, h, body = req(op, url)
    m = re.search(r'<form[^>]+id="kc-form-login"[^>]+action="([^"]+)"', body)
    assert st == 200 and m, f"página de login de Keycloak: {st}"
    st, h, body = req(op, html.unescape(m.group(1)), {"username": user, "password": password(user), "credentialId": ""})
    assert st in (302, 303), f"formulario de Keycloak: {st} (credenciales, LDAP o flujo)"
    return h["Location"]


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok)))
    print(("OK   " if ok else "FAIL ") + name + (": " + detail if detail else ""))


def catalogue_session(user):
    op = session()
    url, _ = follow(op, P + ":32443/", stop=lambda u: u.startswith(P + ":31443/"))
    loc = kc_login(op, url, user)
    url, res = follow(op, loc)
    return op, res


def oidc():
    for user, expect in (("alumno1", 200), ("profesor1", 200)):
        try:
            op, (st, body) = catalogue_session(user)
            st2, _, info = req(op, P + ":32443/oauth2/userinfo")
            groups = json.loads(info).get("groups", []) if st2 == 200 else []
            check(f"OIDC {user} -> catálogo (oauth2-proxy, Keycloak, LDAP)", st == expect,
                  f"HTTP {st}, grupos={sorted(groups)}")
        except (AssertionError, SystemExit) as e:
            check(f"OIDC {user} -> catálogo", False, str(e))


def workstation():
    op, (st, body) = catalogue_session("alumno1")
    m = re.search(r"name=csrf value='([^']+)'", body)
    if st != 200 or not m:
        return check("Estación vscode de alumno1", False, f"catálogo HTTP {st}")
    t0 = time.time()
    st, _, out = req(op, P + ":32443/workstations", {"csrf": m.group(1), "ide": "vscode", "action": "deploy"},
                     headers={"Origin": P + ":32443"}, timeout=420)
    state = json.loads(out) if out.startswith("{") else {}
    check("Estación vscode de alumno1 (POST /workstations)", st in (200, 201) and state.get("status") not in ("ERROR", None),
          f"HTTP {st}, estado={state.get('status')}, {int(time.time() - t0)} s, detalle={str(state.get('message', ''))[:160]}")
    st, _, out = req(op, P + ":32443/workstations/vscode")
    check("Estado de la estación (GET /workstations/vscode)", st == 200, out[:200].replace("\n", " "))


def gitea():
    import base64
    tok = base64.b64encode(f"alumno1:{password('alumno1')}".encode()).decode()
    st, _, out = req(session(), P + ":31447/api/v1/repos/examenes/fibonacci-alumno1",
                     headers={"Authorization": "Basic " + tok})
    name = json.loads(out).get("full_name") if st == 200 else ""
    check("Repositorio examenes/fibonacci-alumno1 en Gitea (alumno1 por LDAP, borde 31447)", st == 200, f"HTTP {st} {name}")


def grafana():
    for user, allowed in (("profesor1", True), ("alumno1", False)):
        op = session()
        try:
            url, res = follow(op, P + ":31445/login/generic_oauth", stop=lambda u: u.startswith(P + ":31443/"))
            loc = kc_login(op, url, user)
            url, res = follow(op, loc)
            st, _, out = req(op, P + ":31445/api/user")
            login = json.loads(out).get("login") if st == 200 else None
            ok = (st == 200 and login == user) if allowed else st != 200
            check(f"Grafana {user} ({'permitido' if allowed else 'denegado'} por apps-grafana)", ok, f"/api/user HTTP {st}")
        except (AssertionError, SystemExit) as e:
            check(f"Grafana {user}", False, str(e))


def prometheus():
    for user, allowed in (("profesor1", True), ("alumno1", False)):
        try:
            op, _ = catalogue_session(user)
            st, _, out = req(op, P + ":31446/api/v1/query?query=up")
            ok = (st == 200 and '"status":"success"' in out) if allowed else st in (401, 403, 302)
            check(f"Prometheus {user} ({'permitido' if allowed else 'denegado'} por apps-grafana)", ok, f"HTTP {st}")
        except (AssertionError, SystemExit) as e:
            check(f"Prometheus {user}", False, str(e))


what = sys.argv[1] if len(sys.argv) > 1 else "all"
for name, fn in (("oidc", oidc), ("gitea", gitea), ("grafana", grafana), ("prometheus", prometheus),
                 ("workstation", workstation)):
    if what in (name, "all"):
        fn()
print(f"resumen: {sum(ok for _, ok in RESULTS)}/{len(RESULTS)} OK")
sys.exit(0 if all(ok for _, ok in RESULTS) else 1)
