# Visual Studio Code

Gráfico Helm para desplegar una estación Visual Studio Code desde Kubeapps. Está adaptado del trabajo de Victoria López Servera para ACTaaS: la imagen es `actaas.local/vscode` (fijada por digest en `values.yaml`), el home del alumno es un PVC, el Service es ClusterIP y `/shared_home` se monta en solo lectura.

El parámetro `podName` es obligatorio (nombre del alumno: minúsculas, cifras y guiones). Ya no existe `ip_server`. La contraseña RDP la genera el propio gráfico en un Secret.

En un despliegue completo el rol `actaas_kubeapps` empaqueta este gráfico y lo publica en el repositorio interno. No hace falta instalarlo a mano.
