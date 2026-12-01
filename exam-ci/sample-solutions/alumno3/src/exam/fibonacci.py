"""Solución de alumno3: correcta pero recursiva sin memoización (exponencial)."""


def _check(n):
    if isinstance(n, bool) or not isinstance(n, int):
        raise TypeError("n debe ser un entero")
    if n < 0:
        raise ValueError("n no puede ser negativo")


def fibonacci(n):
    _check(n)
    if n < 2:
        return n
    return fibonacci(n - 1) + fibonacci(n - 2)


def fibonacci_sequence(n):
    _check(n)
    return [fibonacci(i) for i in range(n)]
