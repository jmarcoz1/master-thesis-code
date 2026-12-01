#!/usr/bin/env python3
"""Secrets de la plataforma ACTaaS (equivale a prepare-secrets.py, https-oidc-secrets.sh y al Secret de Grafana de
keycloak-hardening.py). Solo crea los que faltan; nunca rota ni imprime valores.

Origen de cada valor, por orden: el fichero de credenciales (CREDENTIALS.local o un fichero de vault descifrado,
formato CLAVE=valor) y, si no está, un valor aleatorio que se añade al fichero (chmod 600).
Uso: ensure-secrets.py [--check] --initdb initdb.sql   (KUBECONFIG y ACTAAS_CREDENTIALS_FILE en el entorno)
Salida: nombres de los Secrets creados o pendientes y "cambios pendientes: N"."""
import base64, hashlib, json, os, secrets, subprocess, sys
from pathlib import Path

CHECK = "--check" in sys.argv
INITDB = Path(sys.argv[sys.argv.index("--initdb") + 1])
CRED = Path(os.path.expanduser(os.environ["ACTAAS_CREDENTIALS_FILE"]))


def k(*args, data=None):
    return subprocess.check_output(["kubectl", *args], input=data, text=True)


def read_cred():
    values = {}
    if CRED.exists():
        for line in CRED.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip()
    return values


CREDS = read_cred()
NEW_LINES = []


def value(cred_key, generator):
    if cred_key and CREDS.get(cred_key):
        return CREDS[cred_key]
    v = generator()
    if cred_key:
        CREDS[cred_key] = v
        NEW_LINES.append(f"{cred_key}={v}")
    return v


def gen(n=24):
    return lambda: secrets.token_urlsafe(n)


def fixed(v):
    return lambda: v


def get_secret(name, ns):
    text = k("-n", ns, "get", "secret", name, "--ignore-not-found", "-o", "json")
    if not text.strip():
        return None
    return {key: base64.b64decode(v).decode() for key, v in json.loads(text).get("data", {}).items()}


PENDING = []


def ensure(name, ns, spec, labels=None):
    """spec: {clave_del_secret: (clave_en_CREDENTIALS o None, generador)}"""
    current = get_secret(name, ns)
    if current is not None:
        return current
    PENDING.append(f"{ns}/{name}")
    data = {key: value(cred_key, generator) for key, (cred_key, generator) in spec.items()}
    if CHECK:
        return data
    meta = {"name": name, "namespace": ns, "labels": labels or {"app.kubernetes.io/part-of": "actaas"}}
    k("apply", "-f", "-", data=json.dumps({"apiVersion": "v1", "kind": "Secret", "type": "Opaque",
                                           "metadata": meta, "stringData": data}))
    return data


def guac_hash(password):
    salt = secrets.token_bytes(32)
    digest = hashlib.sha256(password.encode() + salt.hex().upper().encode()).hexdigest()
    return digest.upper(), salt.hex().upper()


def main():
    ensure("mysql-secret", "default", {"root-password": ("MYSQL_ROOT_PASSWORD", gen()),
                                        "username": (None, fixed("guacamole")),
                                        "password": ("MYSQL_PASSWORD", gen()),
                                        "database": (None, fixed("guacamole_db"))})
    ensure("postgres-secret", "default", {"username": (None, fixed("keycloak")),
                                           "password": ("POSTGRES_PASSWORD", gen()),
                                           "database": (None, fixed("keycloak"))})
    ensure("core-admin", "default", {"KEYCLOAK_ADMIN_PASSWORD": ("KEYCLOAK_ADMIN_PASSWORD", gen()),
                                      "JENKINS_ADMIN_PASSWORD": ("JENKINS_ADMIN_PASSWORD", gen()),
                                      "JENKINS_CLIENT_SECRET": ("JENKINS_CLIENT_SECRET", gen())})
    cat = ensure("catalogue-credentials", "actaas", {
        "CATALOGUE_SESSION_SECRET": ("CATALOGUE_SESSION_SECRET", gen(32)),
        "GUAC_ADMIN_USER": (None, fixed("guacadmin")),
        "GUAC_ADMIN_PASSWORD": ("GUAC_ADMIN_PASSWORD", gen()),
        "WORKSTATION_PASSWORD": ("WORKSTATION_PASSWORD", gen())})
    ensure("openldap-credentials", "actaas", {
        "LDAP_ADMIN_PASSWORD": ("LDAP_ADMIN_PASSWORD", gen()),
        "LDAP_BIND_PASSWORD": ("LDAP_BIND_PASSWORD", gen()),
        "ALUMNO1_PASSWORD": ("ALUMNO1_PASSWORD", gen(12)),
        "ALUMNO2_PASSWORD": ("ALUMNO2_PASSWORD", gen(12)),
        "ALUMNO3_PASSWORD": ("ALUMNO3_PASSWORD", gen(12)),
        "PROFESOR1_PASSWORD": ("PROFESOR1_PASSWORD", gen(12))})
    ensure("grafana-admin", "monitoring", {"admin-user": (None, fixed("admin")),
                                            "admin-password": ("GRAFANA_ADMIN_PASSWORD", gen())})
    ensure("workstation-credentials", "actaas", {"password": (None, fixed(cat["WORKSTATION_PASSWORD"]))})
    ensure("actaas-oidc", "actaas", {"client-secret": ("ACTAAS_OIDC_CLIENT_SECRET", lambda: secrets.token_hex(32)),
                                      "cookie-secret": ("ACTAAS_OIDC_COOKIE_SECRET", lambda: secrets.token_hex(16))})
    ensure("grafana-oidc", "monitoring", {"client-secret": ("GRAFANA_OIDC_CLIENT_SECRET", lambda: secrets.token_urlsafe(32))})
    if get_secret("mysql-initdb-private", "default") is None:
        sql = INITDB.read_text()
        digest, salt = guac_hash(cat["GUAC_ADMIN_PASSWORD"])
        sql = sql.replace("CA458A7D494E3BE824F5E1E175A1556C0F8EEF2C2D7DF3633BEC4A29C4411960", digest)
        sql = sql.replace("FE24ADC5E11E2B25288D1704ABE67A79E342ECC26064CE69C5B3177795A82264", salt)
        ensure("mysql-initdb-private", "default", {"initdb.sql": (None, fixed(sql))})
    if NEW_LINES and not CHECK:
        CRED.parent.mkdir(parents=True, exist_ok=True)
        new = not CRED.exists()
        with open(CRED, "a") as f:
            if new:
                f.write("# ACTaaS credentials, DO NOT COMMIT. chmod 600.\n")
            f.write("# Ansible actaas_secrets\n" + "\n".join(NEW_LINES) + "\n")
        CRED.chmod(0o600)
    for name in PENDING:
        print(("pendiente: " if CHECK else "creado: ") + name)
    print(f"cambios pendientes: {len(PENDING) if CHECK else 0}")
    print(f"secrets creados: {0 if CHECK else len(PENDING)}")


if __name__ == "__main__":
    main()
