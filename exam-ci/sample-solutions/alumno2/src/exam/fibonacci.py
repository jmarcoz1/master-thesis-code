"""Solución de alumno2: rápida, pero con un error de uno en la secuencia y validación incompleta."""


def fibonacci(n):
    if not isinstance(n, int):
        raise TypeError("n debe ser un entero")
    a, b = 0, 1
    for _ in range(n):
        a, b = b, a + b
    return a


def fibonacci_sequence(n):
    if not isinstance(n, int):
        raise TypeError("n debe ser un entero")
    seq = [0]
    a, b = 0, 1
    for _ in range(n):
        a, b = b, a + b
        seq.append(a)
    return seq
