#!/usr/bin/env python3
"""Prueba Kubeapps (31448) como un navegador: SSO de Keycloak, grupos, catálogo de Victoria, RBAC del profesor e
instalación de un chart. Sale con código distinto de 0 si alguna comprobación no da el resultado esperado.

Uso: PROFESOR_PASSWORD=... ALUMNO_PASSWORD=... python3 test-kubeapps.py [--solo-lectura] [profesor1] [alumno1] [spyder]
  --solo-lectura: no instala ni desinstala nada (solo inicios de sesión y peticiones GET).
  Sin la opción instala <ide> para el alumno de prueba en kubeapps-apps, comprueba el pod y el RDP y lo desinstala.
Comprobaciones: sin sesión no hay acceso; el profesor entra y ve los charts de victoria-ides; la API rechaza al
profesor en student-alumno1 y kube-system; el alumno (sin grupo profesor ni teachers) recibe 403 de oauth2-proxy y
no llega a la API. No imprime secretos. Salida: 0 correcto, 1 algún fallo, 2 faltan variables."""
import html, http.cookiejar, json, os, re, ssl, subprocess, sys, time, urllib.parse, urllib.request
H = os.environ.get("KUBEAPPS_URL", "https://158.42.104.51:31448")
SOLO_LECTURA = "--solo-lectura" in sys.argv
args = [a for a in sys.argv[1:] if not a.startswith("--")]
prof, alum, ide = (args + ["profesor1", "alumno1", "spyder"][len(args):])[:3]
if not os.environ.get("PROFESOR_PASSWORD") or not os.environ.get("ALUMNO_PASSWORD"):
    print(__doc__); sys.exit(2)
ctx = ssl.create_default_context(cafile=os.environ.get("OIDC_CA", os.path.expanduser("~/actaas-deploy/pki/ca.crt")))
FALLOS = []
def check(ok, texto):
    print(("OK    " if ok else "FALLO ") + texto)
    if not ok: FALLOS.append(texto)
    return ok
class NoErr(urllib.request.HTTPErrorProcessor):
    def http_response(self, req, resp): return resp
    https_response = http_response
def session():
    return urllib.request.build_opener(urllib.request.HTTPSHandler(context=ctx),
                                       urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), NoErr())
def follow(op, url, data=None):
    for _ in range(15):
        r = op.open(url, data, timeout=30); data = None
        if r.status in (301, 302, 303, 307, 308):
            url = urllib.parse.urljoin(url, r.headers["Location"]); r.read(); continue
        return r
    return r
def login(user, pw):
    op = session()
    r = follow(op, H + "/oauth2/start?rd=%2F"); body = r.read().decode("utf-8", "replace")
    m = re.search(r'<form[^>]*id="kc-form-login"[^>]*action="([^"]+)"', body)
    if not m: return op, r.status, False, "sin formulario de Keycloak"
    r = follow(op, html.unescape(m.group(1)), urllib.parse.urlencode({"username": user, "password": pw, "credentialId": ""}).encode())
    body = r.read().decode("utf-8", "replace")
    # La página de Kubeapps es una SPA sin título: basta volver a 31448 (no a Keycloak) con su contenedor raíz;
    # la sesión se demuestra después con las llamadas a la API.
    dentro = r.geturl().startswith(H) and '<div id="root">' in body
    return op, r.status, dentro, "interfaz de Kubeapps" if dentro else r.geturl().split("?")[0]
def api(op, method, path, payload=None):
    req = urllib.request.Request(H + path, data=json.dumps(payload).encode() if payload else None, method=method,
                                 headers={"Content-Type": "application/json"})
    r = op.open(req, timeout=60); b = r.read().decode("utf-8", "replace")
    try: return r.status, json.loads(b)
    except ValueError: return r.status, b[:200]
def msg(d): return d.get("message", "") if isinstance(d, dict) else str(d)
def denegado(st, d):
    m = msg(d)
    return st != 200 and bool(re.search(r"forbidden|cannot|permission|denied", m, re.I)), (re.search(r'User "[^"]+"', m).group(0) if re.search(r'User "[^"]+"', m) else m[:100])
def k(*a): return subprocess.run(["kubectl", *a], capture_output=True, text=True).stdout.strip()
LIST = "/apis/core/packages/v1alpha1/installedpackages?context.cluster=default&context.namespace="

# 1. Sin sesión: la API no responde con datos.
op = session()
st, d = api(op, "GET", LIST + "kubeapps-apps")
check(st in (401, 403, 302) or (st == 200 and not isinstance(d, dict)), f"API sin sesión: {st} (se espera rechazo)")
# 2. Profesor.
op, st, dentro, info = login(prof, os.environ["PROFESOR_PASSWORD"])
check(st == 200 and dentro, f"login {prof}: {st} {info}")
st, d = api(op, "GET", "/apis/core/packages/v1alpha1/availablepackages?context.cluster=default&context.namespace=kubeapps-apps")
ids = sorted(p["availablePackageRef"]["identifier"] for p in d.get("availablePackageSummaries", [])) if isinstance(d, dict) else []
# Versión publicada del chart en el repositorio victoria-ides (la última que anuncia Kubeapps).
vers = {p["availablePackageRef"]["identifier"]: p.get("latestVersion", {}).get("pkgVersion") for p in d.get("availablePackageSummaries", [])} if isinstance(d, dict) else {}
chart = {"codeblocks": "codeblock", "vscode": "vsc"}.get(ide, ide)
check(st == 200 and f"victoria-ides/{chart}" in ids, f"catálogo: {st} {ids} ({chart} {vers.get(f'victoria-ides/{chart}')})")
st, d = api(op, "GET", LIST + "kubeapps-apps")
check(st == 200 and isinstance(d, dict), f"listar kubeapps-apps: {st}")
for ns in ("student-alumno1", "kube-system"):
    st, d = api(op, "GET", LIST + ns); ok, det = denegado(st, d)
    check(ok, f"listar {ns} como {prof}: {st} {det} (se espera rechazo del apiserver)")
name = f"{alum}-{chart}"
body = {"availablePackageRef": {"context": {"cluster": "default", "namespace": "kubeapps"}, "identifier": f"victoria-ides/{chart}",
                                "plugin": {"name": "helm.packages", "version": "v1alpha1"}},
        "targetContext": {"cluster": "default", "namespace": "kubeapps-apps"}, "name": name,
        "values": f"podName: {alum}\n", "pkgVersionReference": {"version": vers.get(f"victoria-ides/{chart}") or "0.2.0"}}
if not SOLO_LECTURA:
    st, d = api(op, "POST", "/apis/core/packages/v1alpha1/installedpackages", body)
    if check(st == 200, f"instalar {name}: {st} {'ok' if st == 200 else msg(d)[:120]}"):
        ph = ""
        for _ in range(60):
            ph = k("-n", "kubeapps-apps", "get", "pod", name, "-o", "jsonpath={.status.phase}/{.status.containerStatuses[0].ready}")
            if ph == "Running/true": break
            time.sleep(5)
        img = k("-n", "kubeapps-apps", "get", "pod", name, "-o", "jsonpath={.status.containerStatuses[0].imageID}")
        check(ph == "Running/true" and "@sha256:" in img, f"pod: {ph} {img}")
        probe = ("import socket;s=socket.create_connection(('%s-service-%s.kubeapps-apps',3389),5);"
                 "s.sendall(bytes.fromhex('030000130ee000000000000100080003000000'));r=s.recv(64);print('OK' if r[:2]==b'\\x03\\x00' and r[5]==0xd0 else 'FAIL')") % (alum, chart)
        rdp = k("-n", "kubeapps-apps", "exec", name, "--", "python3", "-c", probe)
        check(rdp == "OK", f"RDP por el Service: {rdp}")
        path = f"/apis/core/packages/v1alpha1/installedpackages/plugin/helm.packages/v1alpha1/c/default/ns/kubeapps-apps/{name}"
        st, d = api(op, "GET", path)
        check(st == 200, f"detalle: {st} {d.get('installedPackageDetail', {}).get('status', {}).get('reason') if isinstance(d, dict) else d}")
    b2 = json.loads(json.dumps(body)); b2["targetContext"]["namespace"] = "student-alumno1"; b2["name"] = name + "-fuera"
    st, d = api(op, "POST", "/apis/core/packages/v1alpha1/installedpackages", b2); ok, det = denegado(st, d)
    check(ok, f"instalar fuera (student-alumno1): {st} {det}")
    if st == 200:
        api(op, "DELETE", f"/apis/core/packages/v1alpha1/installedpackages/plugin/helm.packages/v1alpha1/c/default/ns/student-alumno1/{name}-fuera")
    st, d = api(op, "DELETE", f"/apis/core/packages/v1alpha1/installedpackages/plugin/helm.packages/v1alpha1/c/default/ns/kubeapps-apps/{name}")
    check(st == 200, f"desinstalar: {st}")
    for _ in range(24):
        if not k("-n", "kubeapps-apps", "get", "pod", name, "-o", "name", "--ignore-not-found"): break
        time.sleep(5)
    print("PVC conservado (bórrese a mano si sobra):", k("-n", "kubeapps-apps", "get", "pvc", "-o", "name") or "ninguno")
# 3. Alumno: oauth2-proxy lo rechaza (403) y no obtiene sesión válida para la API.
op2, st, dentro, info = login(alum, os.environ["ALUMNO_PASSWORD"])
check(st == 403 and not dentro, f"login {alum} (sin grupo profesor ni teachers): {st} {info} (se espera 403)")
st, d = api(op2, "GET", LIST + "kubeapps-apps")
check(not (st == 200 and isinstance(d, dict)), f"API como {alum}: {st} (se espera rechazo)")
print("RESULTADO:", "correcto" if not FALLOS else f"{len(FALLOS)} fallo(s)")
sys.exit(1 if FALLOS else 0)
