# Pipeline de corrección

Código que Jenkins ejecuta en cada corrección.

`Jenkinsfile` crea un pod por ejecución, calcula la huella de referencia de `tests/` y lanza el corrector del lenguaje del examen. `grade.py` valida la estructura, comprueba la huella antes y después de pytest, calcula la nota y publica las métricas; termina con el código 3 si falla la integridad. `verify-tests-hash.sh` calcula la huella SHA-256 de árbol de `tests/` en disco o en un commit de Git.

```bash
./verify-tests-hash.sh --repo /ruta/al/repo-plantilla --path tests
./verify-tests-hash.sh --dir /ruta/al/tests --expect <sha256>
```

El contexto, las plantillas y el corrector de C se describen en `../README.md`.
