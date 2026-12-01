# Imágenes de contenedor

`workstations/base/` es la imagen común (escritorio, xrdp, montaje de volúmenes). Sobre ella se construyen `vscode`, `jupyter`, `eclipse`, `spyder`, `geany`, `bluej` y `codeblocks`. `workstation/` es una imagen anterior de un solo entorno; el despliegue actual usa `workstations/`. `openldap/` es la imagen de prueba del directorio: las contraseñas del LDIF se toman de variables de entorno.

Las imágenes se construyen en el nodo de control y se importan en los nodos, o se publican en un registro propio. El escritorio se ejecuta como root dentro del contenedor, por compatibilidad con xrdp; el aislamiento respecto al nodo lo aportan los espacios de nombres y las NetworkPolicy.

El corrector de C está en `../exam-ci/grader-c/`. La imagen del catálogo se construye a partir de `../manifests/catalogue/` y de los parches de `../catalogue-overlay/`.
