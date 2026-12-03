"""Tests for safe_calc.py - safe numeric expression evaluation."""

import math

import pytest

from src.app.services.solver.quizzes.safe_calc import (
    UnsafeExpressionError,
    recompute,
    safe_eval,
)

pytestmark = pytest.mark.unit


class Given:
    """Test helper for Given step."""

    def __init__(self, name: str, value: float) -> None:
        self.name = name
        self.value = value


class Step:
    """Test helper for Step."""

    def __init__(self, name: str, expr: str) -> None:
        self.name = name
        self.expr = expr


class Quiz:
    """Test helper for NumericQuiz."""

    def __init__(
        self,
        given: list[Given],
        steps: list[Step],
    ) -> None:
        self.given = given
        self.steps = steps


# --- Safe expression tests ---


@pytest.mark.parametrize(
    "expr, names, expected",
    [
        # Basic arithmetic
        ("1 + 2", {}, 3.0),
        ("10 - 4", {}, 6.0),
        ("3 * 4", {}, 12.0),
        ("8 / 2", {}, 4.0),
        ("7 // 2", {}, 3.0),
        ("7 % 3", {}, 1.0),
        ("2 ** 3", {}, 8.0),
        ("-5 + 3", {}, -2.0),
        ("+5 - -3", {}, 8.0),
        # Operator precedence
        ("1 + 2 * 3", {}, 7.0),
        ("(1 + 2) * 3", {}, 9.0),
        ("10 - 2 * 3", {}, 4.0),
        ("2 ** 3 ** 2", {}, 512.0),  # right-associative
        # Variables
        ("a + b", {"a": 1.0, "b": 2.0}, 3.0),
        ("x * y / z", {"x": 6.0, "y": 2.0, "z": 3.0}, 4.0),
        # Constants
        ("pi", {}, math.pi),
        ("e", {}, math.e),
        ("2 * pi", {}, 2 * math.pi),
        # Functions
        ("sqrt(4)", {}, 2.0),
        ("sqrt(a**2 + b**2)", {"a": 3.0, "b": 4.0}, 5.0),
        ("abs(-5)", {}, 5.0),
        ("abs(x)", {"x": -3.5}, 3.5),
        ("min(1, 2, 3)", {}, 1.0),
        ("max(1, 2, 3)", {}, 3.0),
        ("round(3.14159, 2)", {}, 3.14),
        ("round(x)", {"x": 2.7}, 3.0),
        ("ceil(2.1)", {}, 3.0),
        ("floor(2.9)", {}, 2.0),
        ("exp(1)", {}, math.e),
        ("log(e)", {}, 1.0),
        ("log2(8)", {}, 3.0),
        ("log10(100)", {}, 2.0),
        ("sin(0)", {}, 0.0),
        ("cos(0)", {}, 1.0),
        ("tan(0)", {}, 0.0),
        ("sin(pi/2)", {}, 1.0),
        ("cos(pi)", {}, -1.0),
        # Complex expressions
        ("sqrt(a**2 + b**2)", {"a": 3.0, "b": 4.0}, 5.0),
        ("(x + y) * (x - y)", {"x": 5.0, "y": 3.0}, 16.0),
        ("max(a, b) - min(a, b)", {"a": 10.0, "b": 3.0}, 7.0),
    ],
)
def test_safe_eval_valid(expr: str, names: dict[str, float], expected: float) -> None:
    """Test that valid expressions evaluate correctly."""
    result = safe_eval(expr, names)
    assert math.isclose(result, expected, rel_tol=1e-9)


# --- Dangerous expression tests (should raise UnsafeExpressionError) ---


@pytest.mark.parametrize(
    "expr",
    [
        # Imports and code execution
        "__import__('os')",
        "__import__('os').system('ls')",
        "eval('1+1')",
        "exec('x=1')",
        # Attribute access
        "(1).real",
        "(1).imag",
        "x.real",
        "math.pi",
        "os.system",
        # Subscript/index access
        "[1][0]",
        "[1,2,3][1]",
        "x[0]",
        # Lambda and function definitions
        "lambda: 1",
        "lambda x: x + 1",
        # Strings
        "'hello'",
        '"world"',
        "f'{x}'",
        # List/dict/set comprehensions
        "[x for x in range(10)]",
        "{x: x for x in range(3)}",
        "{x for x in range(3)}",
        # Keyword arguments in calls
        "round(x=1.5)",
        "max(a=1, b=2)",
        # Power too large
        "9**9**9",
        "10**10000",
        "2**2000",
        # Function with kwargs (should fail at AST level for Call.keywords)
        # Actually these are caught by keywords=[] check
    ],
)
def test_safe_eval_dangerous(expr: str) -> None:
    """Test that dangerous expressions are rejected."""
    with pytest.raises(UnsafeExpressionError):
        safe_eval(expr, {})


# --- Length and complexity limits ---


def test_expression_too_long() -> None:
    """Test that expressions longer than 200 chars are rejected."""
    long_expr = "1 + " * 100  # > 200 chars
    with pytest.raises(UnsafeExpressionError, match="too long"):
        safe_eval(long_expr, {})


def test_expression_too_complex() -> None:
    """Test that expressions with too many AST nodes are rejected."""
    # Create a deeply nested expression that's short enough to pass length check
    # but has > 100 nodes. Use a single character variable and minimal syntax.
    expr = "x"
    for _ in range(101):  # > 100 nodes
        expr = f"-{expr}"
    with pytest.raises(UnsafeExpressionError, match="too complex"):
        safe_eval(expr, {"x": 1.0})


# --- Exponent limits ---


def test_power_exponent_too_large() -> None:
    """Test that exponents > 1000 are rejected."""
    with pytest.raises(UnsafeExpressionError, match="exponent out of range"):
        safe_eval("2 ** 1001", {})

    with pytest.raises(UnsafeExpressionError, match="exponent out of range"):
        safe_eval("2 ** -1001", {})


def test_power_base_out_of_range() -> None:
    """Test that any base with abs > 1e6 is rejected for power operations."""
    # Base > 1e6 with various exponents - all should be rejected
    with pytest.raises(UnsafeExpressionError, match="base out of range"):
        safe_eval("1e7 ** 2", {})

    with pytest.raises(UnsafeExpressionError, match="base out of range"):
        safe_eval("1e7 ** 1.5", {})

    with pytest.raises(UnsafeExpressionError, match="base out of range"):
        safe_eval("1e7 ** 1", {})

    with pytest.raises(UnsafeExpressionError, match="base out of range"):
        safe_eval("1e7 ** 0.5", {})

    with pytest.raises(UnsafeExpressionError, match="base out of range"):
        safe_eval("1e7 ** 0", {})

    # Negative base < -1e6
    with pytest.raises(UnsafeExpressionError, match="base out of range"):
        safe_eval("(-1e7) ** 2", {})

    with pytest.raises(UnsafeExpressionError, match="base out of range"):
        safe_eval("(-1e7) ** 0.5", {})

    # Base exactly at boundary should be OK
    assert safe_eval("1e6 ** 2", {}) == 1e12
    assert safe_eval("(-1e6) ** 2", {}) == 1e12


# --- Non-finite results ---


def test_division_by_zero() -> None:
    """Test that division by zero raises UnsafeExpressionError."""
    with pytest.raises(UnsafeExpressionError, match="Division by zero"):
        safe_eval("1 / 0", {})

    with pytest.raises(UnsafeExpressionError, match="Division by zero"):
        safe_eval("1 // 0", {})

    with pytest.raises(UnsafeExpressionError, match="Division by zero"):
        safe_eval("1 % 0", {})


def test_overflow() -> None:
    """Test that numeric overflow raises UnsafeExpressionError."""
    with pytest.raises(UnsafeExpressionError, match="not finite"):
        safe_eval("1e300 * 1e300", {})


@pytest.mark.parametrize("expr", ["1 / (1e308 * 1e308)", "min(1, 1e309)", "1 / x"])
def test_reject_non_finite_intermediate_value(expr: str) -> None:
    with pytest.raises(UnsafeExpressionError, match="not finite"):
        safe_eval(expr, {"x": float("inf")})


def test_reject_non_real_power() -> None:
    with pytest.raises(UnsafeExpressionError, match="undefined for these real numbers"):
        safe_eval("(-4) ** 0.5", {})


def test_non_finite_result() -> None:
    """Test that non-finite results (inf, nan) are rejected."""
    # Use expressions that produce inf/nan via allowed operations
    with pytest.raises(UnsafeExpressionError, match="not finite"):
        safe_eval("1e300 * 1e300", {})

    # Very large multiplication producing inf
    with pytest.raises(UnsafeExpressionError, match="not finite"):
        safe_eval("1e200 * 1e200", {})

    # Division producing inf
    with pytest.raises(UnsafeExpressionError, match="Division by zero"):
        safe_eval("1 / 0", {})


def test_log_of_negative() -> None:
    """Test that log of negative raises UnsafeExpressionError."""
    with pytest.raises(UnsafeExpressionError):
        safe_eval("log(-1)", {})


def test_sqrt_of_negative() -> None:
    """Test that sqrt of negative raises UnsafeExpressionError."""
    with pytest.raises(UnsafeExpressionError):
        safe_eval("sqrt(-1)", {})


# --- Unknown names ---


def test_unknown_variable() -> None:
    """Test that unknown variable names are rejected."""
    with pytest.raises(UnsafeExpressionError, match="Unsupported syntax"):
        safe_eval("x + 1", {})


def test_unknown_function() -> None:
    """Test that unknown function names are rejected."""
    with pytest.raises(UnsafeExpressionError, match="Unsupported syntax"):
        safe_eval("unknown_func(1)", {})

    # Wrong number of args raises TypeError, wrapped as UnsafeExpressionError
    with pytest.raises(UnsafeExpressionError):
        safe_eval("sin(1, 2)", {})


# --- Boolean and other constants ---


def test_boolean_constants_rejected() -> None:
    """Test that True/False/None are rejected."""
    with pytest.raises(UnsafeExpressionError):
        safe_eval("True", {})

    with pytest.raises(UnsafeExpressionError):
        safe_eval("False", {})

    with pytest.raises(UnsafeExpressionError):
        safe_eval("None", {})


# --- recompute tests ---


def test_recompute_simple() -> None:
    """Test recompute with simple arithmetic."""
    quiz = Quiz(
        given=[Given("a", 3.0), Given("b", 4.0)],
        steps=[
            Step("c", "a + b"),
            Step("d", "c * 2"),
            Step("answer", "d - 1"),
        ],
    )
    result = recompute(quiz)
    assert math.isclose(result, 13.0)  # (3+4)*2 - 1 = 13


def test_recompute_pythagorean() -> None:
    """Test recompute with Pythagorean theorem."""
    quiz = Quiz(
        given=[Given("a", 3.0), Given("b", 4.0)],
        steps=[
            Step("c", "sqrt(a**2 + b**2)"),
            Step("answer", "c"),
        ],
    )
    result = recompute(quiz)
    assert math.isclose(result, 5.0)


def test_recompute_compound_interest() -> None:
    """Test recompute with compound interest formula."""
    # A = P(1 + r)^t
    quiz = Quiz(
        given=[Given("P", 1000.0), Given("r", 0.05), Given("t", 10.0)],
        steps=[
            Step("factor", "(1 + r) ** t"),
            Step("answer", "P * factor"),
        ],
    )
    result = recompute(quiz)
    expected = 1000 * (1.05**10)
    assert math.isclose(result, expected, rel_tol=1e-9)


def test_recompute_quadratic() -> None:
    """Test recompute with quadratic formula."""
    # x = (-b + sqrt(b^2 - 4ac)) / (2a)
    quiz = Quiz(
        given=[Given("a", 1.0), Given("b", -3.0), Given("c", 2.0)],
        steps=[
            Step("discriminant", "b**2 - 4*a*c"),
            Step("sqrt_disc", "sqrt(discriminant)"),
            Step("answer", "(-b + sqrt_disc) / (2*a)"),
        ],
    )
    result = recompute(quiz)
    assert math.isclose(result, 2.0)  # roots are 1 and 2, we take the larger


def test_recompute_trigonometric() -> None:
    """Test recompute with trigonometric functions."""
    # sin^2(x) + cos^2(x) = 1
    quiz = Quiz(
        given=[Given("x", math.pi / 4)],
        steps=[
            Step("sin_x", "sin(x)"),
            Step("cos_x", "cos(x)"),
            Step("answer", "sin_x**2 + cos_x**2"),
        ],
    )
    result = recompute(quiz)
    assert math.isclose(result, 1.0, rel_tol=1e-9)


def test_recompute_step_order() -> None:
    """Test that steps are evaluated in order and can reference previous."""
    quiz = Quiz(
        given=[Given("x", 2.0)],
        steps=[
            Step("a", "x + 1"),  # 3
            Step("b", "a * 2"),  # 6
            Step("c", "b - a"),  # 3
            Step("answer", "c * x"),  # 6
        ],
    )
    result = recompute(quiz)
    assert math.isclose(result, 6.0)


def test_recompute_single_step() -> None:
    """Test recompute with only one step."""
    quiz = Quiz(
        given=[Given("a", 5.0)],
        steps=[
            Step("answer", "a * 2"),
        ],
    )
    result = recompute(quiz)
    assert math.isclose(result, 10.0)


def test_recompute_propagates_errors() -> None:
    """Test that recompute propagates UnsafeExpressionError from steps."""
    quiz = Quiz(
        given=[Given("a", 1.0)],
        steps=[
            Step("answer", "1 / 0"),
        ],
    )
    with pytest.raises(UnsafeExpressionError, match="Division by zero"):
        recompute(quiz)


def test_recompute_unknown_given() -> None:
    """Test that recompute handles missing given gracefully."""
    # The quiz structure should have all needed givens
    quiz = Quiz(
        given=[Given("a", 1.0)],
        steps=[
            Step("answer", "b + 1"),  # b not in given
        ],
    )
    with pytest.raises(UnsafeExpressionError, match="Unsupported syntax"):
        recompute(quiz)


# --- Syntax error handling ---


def test_syntax_error() -> None:
    """Test that syntax errors are wrapped in UnsafeExpressionError."""
    with pytest.raises(UnsafeExpressionError, match="Invalid syntax"):
        safe_eval("1 +", {})

    with pytest.raises(UnsafeExpressionError, match="Invalid syntax"):
        safe_eval("(1 + 2", {})

    with pytest.raises(UnsafeExpressionError, match="Invalid syntax"):
        safe_eval("1 +* 2", {})


# --- Function argument handling ---


def test_function_wrong_arg_count() -> None:
    """Test that functions with wrong argument count raise error."""
    # sqrt takes 1 arg
    with pytest.raises(UnsafeExpressionError):
        safe_eval("sqrt()", {})

    with pytest.raises(UnsafeExpressionError):
        safe_eval("sqrt(1, 2)", {})

    # min/max take at least 1 arg
    with pytest.raises(UnsafeExpressionError):
        safe_eval("min()", {})

    # round takes 1 or 2 args
    assert safe_eval("round(1.5)", {}) == 2.0
    assert safe_eval("round(1.5, 0)", {}) == 2.0
