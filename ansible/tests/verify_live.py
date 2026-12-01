#!/usr/bin/env python3
"""Verificación en vivo de solo lectura (apartado 15.10 de la documentación técnica).

Solo hace GET contra Keycloak (tras obtener un token de administración que no se imprime) y lecturas con kubectl.
Entorno: KUBECONFIG, PUBLIC_HOST (por omisión 158.42.104.51), ACTAAS_CA (por omisión ~/actaas-deploy/pki/ca.crt).
"""
import base64, json, os, ssl, subprocess, urllib.parse, urllib.request

H = os.environ.get("PUBLIC_HOST", "158.42.104.51")
KC = f"https://{H}:31443"
CTX = ssl.create_default_context(cafile=os.path.expanduser(os.environ.get("ACTAAS_CA", "~/actaas-deploy/pki/ca.crt")))


def k(*args):
    return subprocess.check_output(["kubectl", *args], text=True)


def kc(path, token=None, form=None):
    headers = {"Authorization": "Bearer " + token} if token else {}
    body = urllib.parse.urlencode(form).encode() if form else None
    method = "POST" if form else "GET"
    with urllib.request.urlopen(urllib.request.Request(KC + path, body, headers, method=method), timeout=30,
                                context=CTX) as r:
        return json.loads(r.read())


pw = base64.b64decode(k("-n", "default", "get", "secret", "core-admin",
                        "-o", "jsonpath={.data.KEYCLOAK_ADMIN_PASSWORD}")).decode()
tok = kc("/realms/master/protocol/openid-connect/token",
         form={"grant_type": "password", "client_id": "admin-cli", "username": "admin", "password": pw})["access_token"]
del pw
print("== Clientes del realm actaas (solo los de la plataforma)")
for c in kc("/admin/realms/actaas/clients", tok):
    if c["clientId"] in ("guacamole", "jenkins", "actaas-web", "grafana", "gitea"):
        print(f'{c["clientId"]}: redirectUris={sorted(c.get("redirectUris", []))} webOrigins={sorted(c.get("webOrigins", []))}'
              f' publicClient={c.get("publicClient")} enabled={c.get("enabled")}')
print("realm sslRequired =", kc("/admin/realms/actaas", tok).get("sslRequired"))
print("== Services NodePort o LoadBalancer")
for s in json.loads(k("get", "svc", "-A", "-o", "json"))["items"]:
    if s["spec"]["type"] in ("NodePort", "LoadBalancer"):
        ports = ", ".join(f'{p.get("name", "")}:{p["port"]}->{p.get("nodePort")}' for p in s["spec"]["ports"])
        print(f'{s["metadata"]["namespace"]}/{s["metadata"]["name"]} {s["spec"]["type"]} {ports}')
print("== NetworkPolicy por namespace")
by = {}
for p in json.loads(k("get", "networkpolicy", "-A", "-o", "json"))["items"]:
    by.setdefault(p["metadata"]["namespace"], []).append(p["metadata"]["name"])
for ns in sorted(by):
    print(f"{ns}: {' '.join(sorted(by[ns]))}")
print("== OIDC del apiserver")
pods = json.loads(k("-n", "kube-system", "get", "pod", "-l", "component=kube-apiserver", "-o", "json"))["items"]
print("oidc-issuer-url presente:", any("--oidc-issuer-url" in " ".join(c.get("command", []))
                                     for p in pods for c in p["spec"]["containers"]))
