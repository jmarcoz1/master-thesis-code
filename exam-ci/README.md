# exam-ci

Corrección automática de exámenes de programación en ACTaaS. El alumno entrega con un `git push` a la rama `entrega` de su repositorio en Gitea. Jenkins lanza el job `exam-entrega-<alumno>`, ejecuta las pruebas oficiales y publica la nota en Jenkins, en el Pushgateway y en Grafana.

El despliegue está en [`../ansible/`](../ansible/README.md).

## Arquitectura

![Arquitectura de la entrega por rama](docs/diagrama-entrega-arquitectura.png)

El alumnado y el profesorado entran en Gitea por HTTPS (puerto 31447) a través del borde TLS, o desde la estación por la red interna. La organización `examenes` guarda la plantilla, el repositorio de CI y un repositorio por alumno. El webhook de la organización dispara el job de Jenkins. El corrector corre en un pod efímero del espacio `jenkins-agents`.

## Contenido

| Ruta | Descripción |
|---|---|
| `exam-template/` | Plantilla Python (Fibonacci): enunciado, `exam.yaml`, `src/` y `tests/` |
| `exam-template-c/` | Plantilla C con la misma estructura |
| `sample-solutions/`, `sample-solutions-c/` | Soluciones de prueba (correcta, con errores, y una que agota el tiempo) |
| `ci/Jenkinsfile` | Pipeline: un pod por ejecución, huella de `tests/`, corrector según el lenguaje |
| `ci/grade.py` | Corrector de Python; termina con código 3 si falla la integridad |
| `ci/verify-tests-hash.sh` | Huella SHA-256 de árbol de `tests/` (también en un commit de Git) |
| `grader-c/` | Imagen y punto de entrada del corrector de C |
| `jenkins/exam-entrega-casc.yaml` | Configuración como código de los jobs de entrega |
| `jenkins/jenkins-jobs-auth.groovy` | Plantilla de visibilidad de los jobs |
| `manifests/` | Gitea, Pushgateway, NetworkPolicies y el cuadro de mando de Grafana |
| `dashboard/` | Cuadro de mando exportado |

## Flujo de una entrega

El alumno clona `fibonacci-<usuario>`, trabaja en `main` o en `entrega`, y publica en `entrega`. El job clona la plantilla oficial, el código del alumno y las pruebas de referencia, comprueba la huella de `tests/` y ejecuta el corrector. La nota aparece en Jenkins y en el cuadro de mando de Grafana.

Desde un equipo de trabajo, Gitea está en `https://<host>:31447`. Desde la estación, el remoto puede ser el servicio interno de Gitea. En ambos casos la autenticación es LDAP o SSO.

Un alumno nuevo lo da de alta el catálogo al crear su estación. El profesorado recarga la configuración de Jenkins para que exista el job `exam-entrega-<alumno>`.

## Integridad de las pruebas

El pipeline calcula la huella SHA-256 de árbol de `tests/` en el repositorio del profesor y la compara con la carpeta que va a ejecutar. La huella es el SHA-256 de la lista ordenada «SHA-256 del archivo y ruta relativa», e incluye los archivos ocultos. Si no coinciden, el build falla. El profesor puede reproducirla:

```bash
ci/verify-tests-hash.sh --repo /ruta/al/repo-plantilla --path tests
ci/verify-tests-hash.sh --dir /ruta/al/tests --expect <sha256>
```

`grade.py` vuelve a comprobarla antes y después de pytest. En C, las pruebas van también en la imagen del corrector: si el profesor las cambia en la plantilla sin reconstruir la imagen, el build falla por integridad.

## Limitaciones

El código del alumno se ejecuta en el mismo pod y en el mismo contexto de red que el proceso que publica en el Pushgateway. Un alumno malintencionado podría enviar métricas falsas. Una solución futura es aislar el test en un contenedor sin red y procesar el XML de JUnit desde el controlador.

Las ramas `main` y `entrega` no están protegidas. Gitea usa SQLite sobre NFS, con una sola réplica. El OpenLDAP del laboratorio no está federado con el de la institución.
