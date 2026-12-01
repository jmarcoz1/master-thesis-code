# Despliegue de ACTaaS con Ansible

Recetas que instalan ACTaaS sobre un clúster Kubernetes ya existente: identidad, escritorio remoto, catálogo, monitorización, borde TLS, políticas de red, Jenkins y exam-ci.

## Inventario

`inventory/upv/` describe el laboratorio de validación del GRyCAP. El campo `actaas_public_ip` vale `CHANGE_ME_PUBLIC_IP` y hay que sustituirlo por el nombre o la dirección del clúster. `actaas_kubeconfig`, `actaas_credentials_file` y `actaas_pki_dir` apuntan a ficheros locales que no forman parte de este repositorio. `inventory/minikube/` sirve para un clúster de prueba.

## Requisitos

Un clúster Kubernetes 1.30 o superior (ValidatingAdmissionPolicy), runtime containerd, una clase de almacenamiento (NFS en el laboratorio; `standard` y un aprovisionador NFS en Minikube para el volumen compartido), un motor de NetworkPolicy, y las imágenes propias importadas en los nodos. La PKI y las credenciales permanecen fuera del repositorio. El nodo de control necesita `kubectl`, Helm, Python 3, OpenSSL, Git y Ansible.

## Uso

```bash
cd ansible

ansible-playbook -i inventory/upv playbooks/full.yml --check --diff
ansible-playbook -i inventory/upv playbooks/full.yml
ansible-playbook -i inventory/upv playbooks/full.yml -e actaas_allow_disruptive=true
```

Sin `actaas_allow_disruptive` no se aplican cambios disruptivos (por ejemplo, la configuración OIDC del API server). En Minikube, primero `playbooks/fixtures-minikube.yml` (NFS y OpenLDAP de prueba) y después `playbooks/full.yml`.

`playbooks/platform.yml` instala la plataforma base, `jenkins-ci.yml` y `exam-ci.yml` las capas de corrección, y `site.yml` las tres. El rol `k9s` solo se ejecuta con `--tags k9s`.

Los Secrets los crea el rol `actaas_secrets` si no existen. No se imprimen contraseñas. El catálogo, las NetworkPolicy de cada alumno y las conexiones de Guacamole se crean en tiempo de uso, no desde Ansible.

Jenkins necesita salida a Internet para descargar plugins al arrancar. Las imágenes se construyen a partir de `../docker/`.
