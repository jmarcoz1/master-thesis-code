#!/usr/bin/env bash
set -euo pipefail
# Container runtimes can set an enormous descriptor limit; slapd allocates a
# connection table from it before serving requests.
ulimit -n 1024
export LDAP_ADMIN_HASH="$(slappasswd -s "$LDAP_ADMIN_PASSWORD")"
export LDAP_BIND_HASH="$(slappasswd -s "$LDAP_BIND_PASSWORD")"
export ALUMNO1_HASH="$(slappasswd -s "$ALUMNO1_PASSWORD")"
export ALUMNO2_HASH="$(slappasswd -s "$ALUMNO2_PASSWORD")"
export PROFESOR1_HASH="$(slappasswd -s "$PROFESOR1_PASSWORD")"
umask 077
envsubst < /etc/ldap/actaas.conf > /tmp/slapd.conf
if [[ ! -f /var/lib/ldap/data.mdb ]]; then
  envsubst < /bootstrap.ldif > /tmp/bootstrap.ldif
  # alumno3 (27-11-2026) solo si el Secret trae ALUMNO3_PASSWORD; los Secrets anteriores no la tienen.
  if [[ -n "${ALUMNO3_PASSWORD:-}" ]]; then
    ALUMNO3_HASH="$(slappasswd -s "$ALUMNO3_PASSWORD")"
    printf '\ndn: uid=alumno3,ou=alumno,dc=actaas,dc=local\nobjectClass: inetOrgPerson\nuid: alumno3\ncn: Alumno Tres\nsn: Tres\nmail: alumno3@actaas.local\nuserPassword: %s\n' "$ALUMNO3_HASH" >> /tmp/bootstrap.ldif
    unset ALUMNO3_HASH
  fi
  slapadd -f /tmp/slapd.conf -l /tmp/bootstrap.ldif
  rm /tmp/bootstrap.ldif
fi
exec slapd -f /tmp/slapd.conf -h ldap://0.0.0.0:389 -d 256
