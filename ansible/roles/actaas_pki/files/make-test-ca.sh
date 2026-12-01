#!/usr/bin/env bash
# CA de PRUEBA desechable para el clúster de Minikube (nunca la CA de la UPV). Restringida por nameConstraints al host
# público de la prueba y a localhost. Claves 600 en PKI_DIR; nunca se imprimen. Idempotente: reemite el certificado
# de servidor solo si el host cambia. Uso: make-test-ca.sh <host-ip>
set -euo pipefail
umask 077
HOST=$1
PKI_DIR=${PKI_DIR:?}
mkdir -p "$PKI_DIR"; chmod 700 "$PKI_DIR"; cd "$PKI_DIR"
cat > ca.cnf <<CNF
[req]
distinguished_name = dn
prompt = no
x509_extensions = v3_ca
[dn]
O = ACTaaS TEST (Minikube, desechable)
CN = ACTaaS Minikube Test Root CA
[v3_ca]
basicConstraints = critical, CA:TRUE, pathlen:0
keyUsage = critical, keyCertSign, cRLSign
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always
nameConstraints = critical, permitted;IP:$HOST/255.255.255.255, permitted;IP:127.0.0.1/255.255.255.255, permitted;DNS:localhost
CNF
cat > server.cnf <<CNF
[req]
distinguished_name = dn
prompt = no
[dn]
O = ACTaaS TEST (Minikube, desechable)
CN = $HOST
[v3_srv]
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature, keyEncipherment
extendedKeyUsage = serverAuth
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid,issuer
subjectAltName = IP:$HOST, DNS:localhost
CNF
changed=0
if [[ ! -f ca.key ]] || ! openssl x509 -in ca.crt -noout -ext nameConstraints 2>/dev/null | grep -q "IP:$HOST/"; then
  openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out ca.key 2>/dev/null
  openssl req -x509 -new -key ca.key -sha256 -days 30 -config ca.cnf -out ca.crt
  rm -f server.key server.crt
  changed=1
fi
if [[ ! -f server.key ]] || ! openssl x509 -in server.crt -noout -ext subjectAltName 2>/dev/null | grep -q "IP Address:$HOST\$\|IP Address:$HOST,"; then
  openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out server.key 2>/dev/null
  openssl req -new -key server.key -config server.cnf -out server.csr
  openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -sha256 -days 30 \
    -extfile server.cnf -extensions v3_srv -out server.crt 2>/dev/null
  changed=1
fi
chmod 600 ca.key server.key; chmod 644 ca.crt server.crt
openssl verify -CAfile ca.crt server.crt >/dev/null
[[ $changed == 1 ]] && echo "CA de prueba emitida para $HOST" || echo "CA de prueba sin cambios"
