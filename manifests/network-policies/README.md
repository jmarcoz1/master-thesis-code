# Políticas de red de la infraestructura

`10-actaas-backends.yaml` restringe OpenLDAP, el catálogo, oauth2-proxy y el borde en el espacio `actaas`. `20-default-backends.yaml` hace lo propio con guacd, MySQL, Postgres, Guacamole, Keycloak y Jenkins en `default`.

El motor que las aplica en el laboratorio es kube-router, en modo solo cortafuegos (`../network-policy-engine/kube-router.yaml`). Las políticas de cada espacio `student-*` las crea el catálogo (`services/tenancy.py`).
