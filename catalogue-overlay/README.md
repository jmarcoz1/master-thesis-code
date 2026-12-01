# Parches del catálogo

El código vigente del catálogo está en `../manifests/catalogue/` y en `../charts/workstation/`. Las carpetas de este directorio guardan los parches con los que se construyó cada imagen (identificador de IDE, integración con Gitea, carpeta compartida de solo lectura).

`kubernetes.py.patch` cambia la clase de almacenamiento. `deployment-env-upv.yaml` ajusta el emisor y los orígenes al laboratorio. `shared-ro-20261127/` contiene el Dockerfile y el código de la imagen que monta `/shared_home` en solo lectura para el alumnado, con escritura reservada a `SHARED_WRITERS`.
