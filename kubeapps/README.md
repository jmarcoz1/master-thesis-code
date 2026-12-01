# Kubeapps

Valores y gráficos para que el profesorado despliegue estaciones desde Kubeapps.

`values-kubeapps.yaml` configura el chart de Kubeapps 2.12.1 (paquete `kubeapps-18.0.1.tgz`, imágenes fijadas por digest). `victoria/charts/` son los gráficos de IDE adaptados del TFM de Victoria López Servera: el home es un PVC, el Service es ClusterIP y `/shared_home` se monta siempre en solo lectura. El rol Ansible `actaas_kubeapps` los empaqueta con `helm package` y `helm repo index` y los sirve dentro del clúster.

`guac-sync.py` registra en Guacamole las estaciones creadas desde Kubeapps. El rol lo instala como CronJob.
