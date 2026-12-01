# Jenkins CI

Manifiestos del controlador en el clúster: espacio `jenkins-agents`, RBAC, NetworkPolicies, lista fijada de plugins, configuración como código y Deployment. El despliegue habitual es el rol Ansible `jenkins_ci`, que parte de estos ficheros.

Los alumnos con el grupo `apps-jenkins` pueden ver y lanzar builds; no pueden crear, configurar ni repetir jobs.
