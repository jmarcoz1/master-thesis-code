# Gráficos Helm de las estaciones

`workstation/` es el gráfico que usa el catálogo (imagen, recursos, volúmenes del alumno y carpeta compartida). `vscode/` es una variante anterior, conservada por compatibilidad.

Los gráficos que el profesorado instala desde Kubeapps están en `../kubeapps/victoria/charts/`. Las credenciales de la estación se leen del Secret que indica `credentialsSecret`; lo crea el rol `actaas_secrets` o el propio gráfico de Victoria.

En un despliegue completo no hace falta instalar estos gráficos a mano: el catálogo y Kubeapps lo hacen cuando el usuario pide la estación.
