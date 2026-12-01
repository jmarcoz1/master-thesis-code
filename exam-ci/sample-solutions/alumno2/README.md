# Examen práctico: sucesión de Fibonacci (Python)

**Identificador del examen:** `fibonacci`  
**Lenguaje:** Python 3.11 o superior  
**Fichero que debe entregarse:** `src/exam/fibonacci.py`

## Enunciado

La sucesión de Fibonacci se define como F(0) = 0, F(1) = 1 y F(n) = F(n-1) + F(n-2) para n ≥ 2.

Se deben implementar dos funciones en `src/exam/fibonacci.py`:

1. `fibonacci(n)`: devuelve el término n-ésimo de la sucesión, F(n), como `int`.
2. `fibonacci_sequence(n)`: devuelve una `list` con los n primeros términos, `[F(0), F(1), ..., F(n-1)]`.
   Para `n = 0` se devuelve la lista vacía.

Ambas funciones deben validar su argumento:

* Si `n` no es un entero, se lanza `TypeError`. Los valores `bool` (`True`, `False`) no se aceptan como enteros.
* Si `n` es negativo, se lanza `ValueError`.

La implementación debe ser eficiente: `fibonacci(1000)` y `fibonacci_sequence(1000)` deben terminar en menos de
2 segundos. Una solución recursiva sin memoización no cumple este requisito.

## Estructura obligatoria del proyecto

```
exam-fibonacci/
├── README.md            enunciado (este fichero)
├── exam.yaml            metadatos: examen, alumno, lenguaje y punto de entrada
├── pyproject.toml       configuración de pytest (python >= 3.11)
├── .gitignore
├── src/exam/__init__.py
├── src/exam/fibonacci.py   código del alumno
└── tests/test_fibonacci.py pruebas oficiales del profesor
```

En `exam.yaml` el alumno debe sustituir `student` por su usuario (por ejemplo `alumno1`). No se deben cambiar
los nombres de los ficheros ni de las funciones. Solo se permite la biblioteca estándar.

## Evaluación

La corrección es automática. El sistema de integración continua clona el repositorio completo, comprueba la
estructura, sustituye `tests/` y `pyproject.toml` por la versión oficial del profesor (las modificaciones del
alumno en las pruebas no se tienen en cuenta) y ejecuta pytest con un límite de 2 segundos por prueba.

* **Nota** = pruebas superadas / pruebas totales (de 0 a 10).
* **APROBADO** solo si se superan todas las pruebas; en cualquier otro caso, **SUSPENSO**.
* Si falta `exam.yaml` o `src/exam/fibonacci.py`, la nota es 0.

Para probar en local:

```
python -m venv .venv && . .venv/bin/activate
pip install pytest pytest-timeout
pytest
```
