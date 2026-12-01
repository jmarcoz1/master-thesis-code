"""Pruebas oficiales del examen de Fibonacci (propiedad del profesor).

El sistema de corrección sustituye este fichero por la versión oficial antes de ejecutar las pruebas.
"""
import pytest

from exam.fibonacci import fibonacci, fibonacci_sequence


def _reference(n):
    a, b = 0, 1
    for _ in range(n):
        a, b = b, a + b
    return a


FIRST_15 = [0, 1, 1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144, 233, 377]


@pytest.mark.parametrize("n,expected", list(enumerate(FIRST_15)))
def test_fibonacci_primeros_terminos(n, expected):
    assert fibonacci(n) == expected


def test_fibonacci_devuelve_int():
    assert type(fibonacci(10)) is int


@pytest.mark.parametrize("n,expected", [(50, 12586269025), (90, 2880067194370816120),
                                        (100, 354224848179261915075)])
def test_fibonacci_valores_grandes(n, expected):
    assert fibonacci(n) == expected


def test_fibonacci_eficiente_n_1000():
    assert fibonacci(1000) == _reference(1000)


def test_sequence_vacia():
    assert fibonacci_sequence(0) == []


def test_sequence_un_elemento():
    assert fibonacci_sequence(1) == [0]


def test_sequence_primeros_15():
    assert fibonacci_sequence(15) == FIRST_15


def test_sequence_devuelve_list():
    assert isinstance(fibonacci_sequence(5), list)


def test_sequence_longitud_1000_eficiente():
    seq = fibonacci_sequence(1000)
    assert len(seq) == 1000
    assert seq[-1] == _reference(999)


def test_sequence_coherente_con_fibonacci():
    assert fibonacci_sequence(30) == [fibonacci(i) for i in range(30)]


@pytest.mark.parametrize("func", [fibonacci, fibonacci_sequence], ids=["fibonacci", "sequence"])
@pytest.mark.parametrize("n", [-1, -10])
def test_negativo_lanza_value_error(func, n):
    with pytest.raises(ValueError):
        func(n)


@pytest.mark.parametrize("func", [fibonacci, fibonacci_sequence], ids=["fibonacci", "sequence"])
@pytest.mark.parametrize("value", [3.0, "5", None, True, False], ids=["float", "str", "none", "true", "false"])
def test_no_entero_lanza_type_error(func, value):
    with pytest.raises(TypeError):
        func(value)
