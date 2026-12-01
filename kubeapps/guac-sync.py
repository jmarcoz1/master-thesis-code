"""Crea en Guacamole la conexión de cada puesto desplegado desde Kubeapps (namespace kubeapps-apps) y borra las de
puestos que ya no existen. Reutiliza el cliente de Guacamole del catálogo (/app/services/guacamole.py, misma imagen).
Conexión "kubeapps-<podName>-<chart>" hacia "<podName>-service-<chart>.kubeapps-apps", usuario root, contraseña del
Secret "<podName>-<chart>-rdp", asignada al usuario de Guacamole <podName> (el alumno, como en los charts de Victoria
López Servera). No imprime secretos."""
import base64, json, os, sys
sys.path.insert(0, "/app")
from kubernetes import client, config  # noqa: E402
from services.guacamole import Guacamole  # noqa: E402

NS, PREFIX = "kubeapps-apps", "kubeapps-"
config.load_incluster_config()
v1 = client.CoreV1Api()
remote = json.load(open("/app/catalogue.json"))["vscode"]["remote"].get("parameters", {})
existing, ready = set(), {}
for pod in v1.list_namespaced_pod(NS, label_selector="app.kubernetes.io/component=kubeapps-workstation").items:
    app = (pod.metadata.labels or {}).get("app", "")
    if "-" not in app:
        continue
    existing.add(PREFIX + app)
    statuses = pod.status.container_statuses or []
    if pod.status.phase == "Running" and statuses and all(s.ready for s in statuses):
        ready[PREFIX + app] = app.rsplit("-", 1)
created = deleted = 0
with Guacamole(os.environ["GUACAMOLE_API"], os.environ["GUAC_PROVISIONER_USER"], os.environ["GUAC_PROVISIONER_PASSWORD"]) as g:
    for name, (user, chart) in sorted(ready.items()):
        host = f"{user}-service-{chart}.{NS}.svc.cluster.local"
        if g.get_connection(name, host) is None:
            pw = base64.b64decode(v1.read_namespaced_secret(f"{user}-{chart}-rdp", NS).data["password"]).decode()
            ident = g.create_connection(name, {"hostname": host, "port": "3389", "username": "root", "password": pw, **remote})
            g.assign_connection(user, ident)
            created += 1
            print(f"creada {name} -> {host}, asignada a {user}")
    for c in list(g.list_connections().values()):
        if c["name"].startswith(PREFIX) and c["name"] not in existing:
            g.call("DELETE", "/connections/" + c["identifier"])
            deleted += 1
            print(f"borrada {c['name']}")
print(f"puestos listos={len(ready)} creadas={created} borradas={deleted}")
