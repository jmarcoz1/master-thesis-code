# ACTaaS

ACTaaS es una plataforma docente desarrollada en la Universitat Politècnica de València que ofrece entornos de programación en la nube. El estudiante trabaja en un escritorio remoto; el profesorado publica exámenes, lanza la corrección automática y consulta los resultados.

Este repositorio contiene el código utilizado y desarrollado en el Trabajo de Fin de Máster de Jorge Marco Arraez, Máster en Computación en la Nube y de Altas Prestaciones, ETSInf UPV, curso 2026-27, dirigido por J. Damián Segrelles Quilis y Amanda Calatrava Arroyo (GRyCAP).

## Arquitectura

El diseño es independiente del proveedor. El clúster Kubernetes puede provisionarse con el [Infrastructure Manager](https://www.grycap.upv.es/im/overview.php) sobre un proveedor público o privado. Este repositorio parte de un clúster ya disponible: Ansible instala la plataforma (identidad, escritorios, catálogo, corrección de exámenes, monitorización, Kubeapps, borde TLS y políticas de red) y Helm describe las estaciones de trabajo.

La validación se hizo en el laboratorio OpenNebula del GRyCAP, un clúster de tres máquinas virtuales. Ese entorno condiciona las pruebas y algunas decisiones operativas, no el diseño de la plataforma. En el inventario, la dirección de acceso se indica con `CHANGE_ME_PUBLIC_IP`.

## Contenido

| Ruta | Contenido |
|---|---|
| `ansible/` | Playbooks y roles de despliegue |
| `charts/` | Gráficos Helm de las estaciones del catálogo |
| `kubeapps/` | Valores de Kubeapps, gráfico empaquetado 18.0.1 y charts de Victoria |
| `docker/` | Imágenes de las estaciones y de OpenLDAP |
| `manifests/` | Manifiestos Kubernetes de la plataforma |
| `catalogue-overlay/` | Parches con los que se construyó la imagen del catálogo |
| `exam-ci/` | Plantillas de examen, corrector, pipeline de Jenkins y cuadros de mando |
| `monitoring/` | Valores de Prometheus y Grafana |
| `config.env.example` | Variables de ejemplo para un entorno local |

No se incluyen scripts operativos de un solo uso. El despliegue duradero está en Ansible.

## Despliegue

Hace falta un clúster Kubernetes 1.30 o superior, `kubectl`, Helm 3, Ansible, Python 3, OpenSSL y Git. Las credenciales y la PKI quedan fuera del repositorio (`CREDENTIALS.local` y `pki/`). El rol `actaas_secrets` crea los Secrets si no existen. Las imágenes se construyen desde `docker/` y se importan en los nodos, o se publican en un registro propio.

El inventario `ansible/inventory/upv/` describe el laboratorio de validación. Hay que fijar `actaas_public_ip` y las rutas de kubeconfig, credenciales y PKI. Para una prueba local está `ansible/inventory/minikube/`.

```bash
cd ansible
ansible-playbook -i inventory/upv playbooks/full.yml --check --diff
ansible-playbook -i inventory/upv playbooks/full.yml
# Las tareas disruptivas (por ejemplo, el API server) exigen el flag explícito:
ansible-playbook -i inventory/upv playbooks/full.yml -e actaas_allow_disruptive=true
```

La guía del inventario y de los playbooks está en `ansible/README.md`.

## Corrección de exámenes

Cada alumno tiene un repositorio en Gitea. Un `git push` a la rama `entrega` dispara el job `exam-entrega-<alumno>` en Jenkins. El pipeline clona la plantilla oficial, el código del alumno y las pruebas de referencia, ejecuta el corrector (pytest o la imagen `exam-grader-c`) y publica la nota.

Antes de corregir se calcula la huella SHA-256 de árbol de la carpeta `tests/` del profesor y se compara con la que se va a ejecutar. Si no coinciden, el build falla. En un equipo de trabajo:

```bash
exam-ci/ci/verify-tests-hash.sh --repo /ruta/al/repo-plantilla --path tests
exam-ci/ci/verify-tests-hash.sh --dir /ruta/al/tests --expect <sha256>
```

Los detalles están en `exam-ci/README.md`.

## Seguridad

Los valores sensibles de este repositorio son marcadores `CHANGE_ME` o se leen de Secrets y de `CREDENTIALS.local`. No hay que desactivar la verificación TLS.

Las estaciones ejecutan el escritorio como root dentro del contenedor, por compatibilidad con xrdp y con los paquetes de cada entorno. El aislamiento respecto al nodo lo aportan los espacios de nombres y las NetworkPolicy.

El código del alumno se ejecuta en el mismo pod que publica los resultados en el Pushgateway. Un alumno malintencionado podría enviar métricas falsas. Una solución futura es aislar el test en un contenedor sin red y procesar el XML de JUnit desde el controlador.

La versión de Jenkins está fijada para reproducir el entorno validado. Llevar la plataforma a producción exigiría actualizarla y revisar los avisos de seguridad de los plugins.

## Créditos y licencia

ACTaaS es un proyecto del grupo GRyCAP. Este repositorio se apoya en ese trabajo y en TFM anteriores, y añade el código de este trabajo (Ansible, exam-ci, parches del catálogo, Kubeapps, endurecimiento y monitorización). El proyecto original está en [grycap/ACTaaS](https://github.com/grycap/ACTaaS).

TODO: el repositorio original no declara una licencia. Antes de añadir un archivo `LICENSE` hay que acordarla con los tutores y con GRyCAP.

Autor: Jorge Marco Arraez. Tutores: J. Damián Segrelles Quilis y Amanda Calatrava Arroyo (GRyCAP, UPV).
