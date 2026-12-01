# Examen p1face (C)

Práctica P1 *Basic Sequential Programs (Face)* del repositorio grycap/ACTaaS. Completa `src/exercise1.c` a
`src/exercise5.c` y cambia `student` en `exam.yaml`. La corrección compila cada ejercicio con
`gcc -Wall -Wno-main -lm` y ejecuta las pruebas oficiales `practices/P1/Face/unittests` (commit 89ae643).

## Pruebas de referencia (`tests/`)

`tests/` es una copia sin modificar de `practices/P1/Face/unittests` de grycap/ACTaaS en el commit
89ae643f4ae2bbf0814f188247c1b9dc405876bc (mismos diez archivos que instala la imagen del corrector de C).
El pipeline calcula la huella de esta carpeta en el commit de la plantilla y la compara con la de las pruebas que
ejecuta la imagen; si no coinciden, el build falla. Si se cambian estas pruebas hay que reconstruir la imagen
`exam-grader-c` con las mismas, o el build fallará por integridad. No añadir aquí otros archivos.
Huella sha256 de árbol esperada: `468a6100169c560006166521120943399de5985260c7347bfb3cb6a04393d3c9`.
