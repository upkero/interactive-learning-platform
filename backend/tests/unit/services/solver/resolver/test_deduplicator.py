"""Property-тесты для params_equal (SCRUM-2.4)."""

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from src.app.services.solver.resolver.deduplicator import NUMBER_TOLERANCE, params_equal

pytestmark = pytest.mark.unit


# ============================================================================
# Числа: ±5% tolerance
# ============================================================================


@given(
    a=st.floats(allow_nan=False, allow_infinity=False, width=64),
    delta=st.floats(min_value=0, max_value=NUMBER_TOLERANCE * 0.99, allow_nan=False, allow_infinity=False, width=64),
)
def test_numbers_within_5_percent_are_equal(a: float, delta: float) -> None:
    """Числа в пределах ±5% от max(|a|, |b|) считаются равными (граница включительно)."""
    if a == 0:
        # Специальный случай: нули равны нулю
        for delta_val in [0, 0.01, 0.05]:
            b = delta_val
            assert params_equal(0, b) is (b == 0)
        return

    # Вычисляем b так, чтобы |a - b| < 5% от max(|a|, |b|) (строго меньше для property теста)
    max_abs = abs(a)
    offset = delta * max_abs
    b = a + offset if a >= 0 else a - offset

    # Numbers within 5 percent are equal.
    assert params_equal(a, b) is True, f"a={a}, b={b}, delta={delta}"


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        (10**309, 100, False),
        (10**309, 95 * 10**307, True),
        (10**309, 95 * 10**307 - 1, False),
        (18 * 10**307, 1.75e308, True),
    ],
)
def test_numbers_beyond_float_range(a: int, b: int | float, expected: bool) -> None:
    assert params_equal({"value": a}, {"value": b}) is expected
    assert params_equal({"value": b}, {"value": a}) is expected


def test_numbers_outside_5_percent_are_not_equal() -> None:
    """Числа вне пределов ±5% от max(|a|, |b|) не считаются равными (property тест)."""

    @given(
        a=st.floats(
            allow_nan=False,
            allow_infinity=False,
            width=64,
            max_value=1e10,
            min_value=-1e10,
            exclude_min=True,
            exclude_max=True,
        ),
        b=st.floats(
            allow_nan=False,
            allow_infinity=False,
            width=64,
            max_value=1e10,
            min_value=-1e10,
            exclude_min=True,
            exclude_max=True,
        ),
    )
    def inner_test(a: float, b: float) -> None:
        max_abs = max(abs(a), abs(b))
        if max_abs == 0:
            return  # Zeros are covered by another test

        # Move b outside the boundary (by 6 percent) when it is inside.
        step = 0.06 * max_abs
        b_new = (b + step if b > a else b - step) if abs(a - b) <= NUMBER_TOLERANCE * max_abs else b

        # For denormalized numbers the tolerance does not work reliably.
        if max_abs < 1e-300:
            return
        assert params_equal(a, b_new) is False, f"a={a}, b={b_new}"

    inner_test()


def test_number_sign_is_considered() -> None:
    """Numbers with different signs are never equal (property test)."""

    @given(
        a=st.floats(allow_nan=False, allow_infinity=False, width=64, max_value=1000, min_value=-1000),
        b=st.floats(allow_nan=False, allow_infinity=False, width=64, max_value=1000, min_value=-1000),
    )
    def inner_test(a: float, b: float) -> None:
        # Different signs: |a - b| = |a| + |b| > max(|a|, |b|), so the relative
        # tolerance of 5 percent can never be met.
        if a * b < 0:
            assert params_equal(a, b) is False, f"Different signs: a={a}, b={b}"
            assert params_equal(b, a) is False, f"Different signs: a={a}, b={b}"

    inner_test()


# ============================================================================
# Bool: True != 1, False != 0
# ============================================================================


@given(b=st.booleans())
def test_bool_not_equal_to_int(b: bool) -> None:
    """Bool не равен int 0 или 1."""
    int_val = 1 if b else 0
    assert params_equal(b, int_val) is False, f"{b} != {int_val}"


def test_bool_true_equals_true() -> None:
    """True равно True."""
    assert params_equal(True, True) is True


def test_bool_false_equals_false() -> None:
    """False равно False."""
    assert params_equal(False, False) is True


def test_int_not_equal_to_bool() -> None:
    """Целые числа не равны bool."""
    for i in range(-10, 11):
        assert params_equal(i, bool(i)) is False, f"{i} != {bool(i)}"


# ============================================================================
# Строки: точное равенство, регистр и пробелы значимы
# ============================================================================


@given(s=st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126)))
def test_string_exact_equality_same(s: str) -> None:
    """Одинаковые строки равны."""
    assert params_equal(s, s) is True


@given(
    s1=st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126)),
    s2=st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126)),
)
def test_string_equality_reflexive(s1: str, s2: str) -> None:
    """Строки равны только если идентичны."""
    assert params_equal(s1, s2) == (s1 == s2)


def test_string_case_sensitive() -> None:
    """Регистр строк учитывается."""
    assert params_equal("test", "test") is True
    assert params_equal("test", "Test") is False
    assert params_equal("TEST", "test") is False


def test_string_whitespace_significant() -> None:
    """Пробелы в строках значимы."""
    assert params_equal("hello", "hello") is True
    assert params_equal("hello ", "hello") is False
    assert params_equal(" hello", "hello") is False
    assert params_equal("hello\t", "hello") is False


def test_string_unicode() -> None:
    """Unicode символы учитываются."""
    assert params_equal("café", "café") is True
    assert params_equal("café", "cafe") is False


# ============================================================================
# Словари: рекурсивное сравнение
# ============================================================================


@given(
    d=st.dictionaries(
        keys=st.text(min_size=1, max_size=5),
        values=st.integers(min_value=-100, max_value=100),
        min_size=1,
        max_size=5,
    )
)
def test_dict_same_keys_equal(d: dict[str, Any]) -> None:
    """Dictionaries with equal keys are equal."""
    assert params_equal(d, d.copy()) is True


@given(
    d1=st.dictionaries(
        keys=st.text(min_size=1, max_size=3),
        values=st.integers(min_value=-10, max_value=10),
        min_size=2,
        max_size=4,
    ),
    d2=st.dictionaries(
        keys=st.text(min_size=1, max_size=3),
        values=st.integers(min_value=-10, max_value=10),
        min_size=2,
        max_size=4,
    ),
)
def test_dict_different_keys_not_equal(d1: dict[str, Any], d2: dict[str, Any]) -> None:
    """Dictionaries with different keys are not equal."""
    if d1.keys() != d2.keys():
        assert params_equal(d1, d2) is False


@given(
    depth=st.integers(min_value=1, max_value=5),
    leaf_value=st.integers(min_value=-100, max_value=100),
)
def test_dict_nested_arbitrary_depth(depth: int, leaf_value: int) -> None:
    """Вложенные словари любой глубины сравниваются рекурсивно."""

    def build_nested(current_depth: int) -> Any:
        if current_depth == 0:
            return leaf_value
        keys = ["a", "b", "c"]
        return {k: build_nested(current_depth - 1) for k in keys[: depth % 3 + 1]}

    nested = build_nested(depth)
    assert params_equal(nested, nested) is True


def test_dict_deeply_nested_equality() -> None:
    """Глубоко вложенные словари равны при одинаковой структуре."""
    d1 = {"a": {"b": {"c": {"d": 1}}}}
    d2 = {"a": {"b": {"c": {"d": 1}}}}
    assert params_equal(d1, d2) is True


def test_dict_deeply_nested_inequality() -> None:
    """Глубоко вложенные словари не равны при различии в значениях."""
    d1 = {"a": {"b": {"c": {"d": 1}}}}
    d2 = {"a": {"b": {"c": {"d": 2}}}}
    assert params_equal(d1, d2) is False


def test_dict_nested_with_exact_equal_numbers() -> None:
    """Dicts with equal numbers are equal."""
    d1 = {"a": 100, "b": 105}
    d2 = {"a": 100, "b": 105}
    assert params_equal(d1, d2) is True


def test_dict_nested_with_different_numbers_outside_tolerance() -> None:
    """Dicts with numbers outside tolerance are not equal."""
    d1 = {"a": 100, "b": 102}  # 2% difference - inside tolerance

    # 102 and 95: difference 7, max_abs=102, 7/102 ≈ 6.86% > 5%
    assert params_equal(d1, {"a": 100, "b": 102}) is True  # identical
    assert params_equal({"a": 100, "b": 102}, {"a": 100, "b": 95}) is False  # outside tolerance


# ============================================================================
# Массивы: точное равенство, порядок значим
# ============================================================================


@given(lst=st.lists(st.integers(min_value=-100, max_value=100), min_size=0, max_size=10))
def test_list_same_list_equal(lst: list[int]) -> None:
    """Одинаковые массивы равны."""
    assert params_equal(lst, lst.copy()) is True


@given(lst=st.lists(st.integers(min_value=-100, max_value=100), min_size=0, max_size=10))
def test_list_identical_lists_equal(lst: list[int]) -> None:
    """Идентичные списки равны."""
    assert params_equal(lst, lst) is True


def test_list_exact_equality() -> None:
    """Списки сравниваются точно."""
    assert params_equal([5, 3, 8], [5, 3, 8]) is True
    assert params_equal([5, 3, 8], [5, 3, 8.2]) is False
    assert params_equal([1, 2, 3], [3, 2, 1]) is False  # Порядок значим


def test_list_order_matters() -> None:
    """Порядок элементов в массиве значим."""
    assert params_equal([1, 2, 3], [1, 2, 3]) is True
    assert params_equal([1, 2, 3], [3, 2, 1]) is False
    assert params_equal([1, 2], [1, 2, 3]) is False
    assert params_equal([1, 2, 3], [1, 2]) is False


def test_list_exact_comparison_no_tolerance() -> None:
    """Lists have no tolerance for numbers - exact comparison."""
    # [5,3,8] != [5,3,8.2]
    assert params_equal([5, 3, 8], [5, 3, 8.2]) is False
    # [100, 105] != [100, 106] (хотя 105 и 106 в пределах 5% от 100)
    assert params_equal([100, 105], [100, 106]) is False


def test_list_different_lengths() -> None:
    """Списки разной длины не равны."""
    assert params_equal([], [1]) is False
    assert params_equal([1], []) is False
    assert params_equal([1, 2], [1, 2, 3]) is False


def test_list_nested_structures() -> None:
    """Вложенные структуры в списках сравниваются корректно."""
    d1 = {"x": 1}
    d2 = {"x": 1}
    assert params_equal([d1], [d2]) is True


# ============================================================================
# None и другие типы: точное равенство
# ============================================================================


def test_none_equality() -> None:
    """None равен None."""
    assert params_equal(None, None) is True


def test_none_not_equal_other() -> None:
    """None не равен другим типу."""
    assert params_equal(None, 0) is False
    assert params_equal(None, "") is False
    assert params_equal(None, False) is False
    assert params_equal(None, []) is False
    assert params_equal(None, {}) is False


@given(value=st.floats(allow_nan=False, allow_infinity=False, width=64))
def test_float_exact_equality(value: float) -> None:
    """Numbers are compared with tolerance (property test)."""
    assert params_equal(value, value) is True


@given(
    a=st.floats(allow_nan=False, allow_infinity=False, width=64),
    b=st.floats(allow_nan=False, allow_infinity=False, width=64),
)
def test_float_equality_with_tolerance(a: float, b: float) -> None:
    """Числа равны, если разница <= 5% от max(|a|, |b|)."""
    max_abs = max(abs(a), abs(b))
    if max_abs == 0:
        # Both zeros
        assert params_equal(a, b) is (a == b)
    else:
        expected = abs(a - b) <= NUMBER_TOLERANCE * max_abs
        assert params_equal(a, b) == expected, f"a={a}, b={b}, max_abs={max_abs}"


# ============================================================================
# Граничные тесты 5% vs 6%
# ============================================================================


def test_boundary_5_percent() -> None:
    """Граничный тест: ровно 5% vs чуть больше 5%."""
    # Ровно 5%
    assert params_equal(100.0, 105.0) is True
    assert params_equal(100.0, 95.0) is True
    assert params_equal(-100.0, -105.0) is True
    assert params_equal(-100.0, -95.0) is True

    # Чуть больше 5% (6%)
    assert params_equal(100.0, 106.0) is False
    assert params_equal(100.0, 94.0) is False


def test_boundary_5_vs_6_percent() -> None:
    """Сравнение: 5% (равны) vs 6% (не равны)."""
    # 5% граница
    assert params_equal(50.0, 52.5) is True
    assert params_equal(50.0, 47.5) is True

    # 6% за границей
    assert params_equal(50.0, 53.0) is False
    assert params_equal(50.0, 47.0) is False


# Явные примеры на границе 5%
def test_explicit_boundary_5_percent_examples() -> None:
    """Явные примеры на границе 5%."""
    # 5% граница - должны быть равны
    assert params_equal(100.0, 105.0) is True
    assert params_equal(100.0, 95.0) is True
    assert params_equal(0.0, 0.0) is True

    # за границей - не равны
    assert params_equal(100.0, 106.0) is False
    assert params_equal(100.0, 94.0) is False
