"""Safe numeric expression evaluation for quiz verification.

This module provides a safe evaluator for numeric expressions using AST
with a strict whitelist of allowed nodes, functions, and constants.
"""

import ast
import math
import operator
from collections.abc import Callable, Sequence
from typing import Protocol

# Binary operators allowed in expressions
_BIN_OPS: dict[type[ast.AST], Callable[[float, float], float]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: math.pow,
}

# Unary operators allowed in expressions
_UNARY_OPS: dict[type[ast.AST], Callable[[float], float]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

# Type alias for allowed functions
_FuncType = Callable[..., float]

# Allowed functions from math module
_FUNCS: dict[str, _FuncType] = {
    "sqrt": math.sqrt,
    "log": math.log,
    "log2": math.log2,
    "log10": math.log10,
    "exp": math.exp,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "ceil": math.ceil,
    "floor": math.floor,
    "abs": abs,
    "min": min,
    "max": max,
    "round": round,
}

# Allowed constants
_CONSTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}

# Expression limits
_MAX_EXPR_LENGTH = 200
_MAX_AST_NODES = 100
_MAX_POW_EXPONENT = 1000
_MAX_POW_BASE = 1e6


class UnsafeExpressionError(ValueError):
    """Raised when an expression contains disallowed syntax or is unsafe."""

    pass


class GivenProtocol(Protocol):
    """Protocol for Given item (read-only access)."""

    @property
    def name(self) -> str: ...
    @property
    def value(self) -> float: ...


class StepProtocol(Protocol):
    """Protocol for Step item (read-only access)."""

    @property
    def name(self) -> str: ...
    @property
    def expr(self) -> str: ...


class NumericQuizProtocol(Protocol):
    """Protocol for NumericQuiz to avoid circular imports.

    The actual NumericQuiz class is defined in schemas.py and has:
    - given: sequence of objects with .name (str) and .value (float)
    - steps: sequence of objects with .name (str) and .expr (str)
    """

    @property
    def given(self) -> Sequence[GivenProtocol]: ...
    @property
    def steps(self) -> Sequence[StepProtocol]: ...


def safe_eval(expr: str, names: dict[str, float]) -> float:
    """Safely evaluate a numeric expression.

    Args:
        expr: Python expression string (max 200 chars, max 100 AST nodes).
        names: Dictionary of variable names to float values.

    Returns:
        The evaluated result as a float.

    Raises:
        UnsafeExpressionError: If expression is too long, too complex,
            contains disallowed syntax, would overflow, divides by zero,
            or produces a non-real or non-finite value.
    """
    if len(expr) > _MAX_EXPR_LENGTH:
        raise UnsafeExpressionError("Expression is too long.")

    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise UnsafeExpressionError(f"Invalid syntax: {exc.msg}") from exc

    if sum(1 for _ in ast.walk(tree)) > _MAX_AST_NODES:
        raise UnsafeExpressionError("Expression is too complex.")

    # Merge constants with provided names
    env = {**_CONSTS, **names}
    return float(_eval_node(tree.body, env))


def _eval_node(node: ast.AST, names: dict[str, float]) -> float:
    """Validate each result before another operation can consume it."""
    value = _evaluate(node, names)
    if not math.isfinite(value):
        raise UnsafeExpressionError("Result is not finite.")
    return value


def _evaluate(node: ast.AST, names: dict[str, float]) -> float:
    match node:
        case ast.Constant(value=int() | float() as v) if not isinstance(v, bool):
            return float(v)
        case ast.Name(id=name) if name in names:
            return names[name]
        case ast.BinOp(left=left, op=op, right=right) if type(op) in _BIN_OPS:
            a = _eval_node(left, names)
            b = _eval_node(right, names)
            if isinstance(op, ast.Pow):
                # Check exponent bounds to prevent overflow
                if abs(b) > _MAX_POW_EXPONENT:
                    raise UnsafeExpressionError("Power exponent out of range.")
                # Check base bounds: any base with abs > 1e6 is rejected for power
                if abs(a) > _MAX_POW_BASE:
                    raise UnsafeExpressionError("Power base out of range.")
            try:
                return _BIN_OPS[type(op)](a, b)
            except ZeroDivisionError as exc:
                raise UnsafeExpressionError("Division by zero.") from exc
            except OverflowError as exc:
                raise UnsafeExpressionError("Numeric overflow.") from exc
            except ValueError as exc:
                raise UnsafeExpressionError("Power is undefined for these real numbers.") from exc
        case ast.UnaryOp(op=op, operand=operand) if type(op) in _UNARY_OPS:
            return _UNARY_OPS[type(op)](_eval_node(operand, names))
        case ast.Call(func=ast.Name(id=fn), args=args, keywords=[]) if fn in _FUNCS:
            try:
                evaluated_args = [_eval_node(a, names) for a in args]
                # Special handling for round: second argument must be int
                if fn == "round" and len(evaluated_args) == 2:
                    evaluated_args[1] = int(evaluated_args[1])
                return _FUNCS[fn](*evaluated_args)
            except (ValueError, OverflowError, ZeroDivisionError, TypeError) as exc:
                raise UnsafeExpressionError(f"Function {fn!r} error: {exc}") from exc
    raise UnsafeExpressionError(f"Unsupported syntax: {type(node).__name__}")


def recompute(quiz: NumericQuizProtocol) -> float:
    """Recompute a numeric quiz by evaluating steps in order.

    Args:
        quiz: An object with .given (list of {name, value}) and
            .steps (list of {name, expr}). The last step's name gives
            the final answer.

    Returns:
        The computed answer as float.

    Raises:
        UnsafeExpressionError: If any step expression is unsafe.
    """
    names: dict[str, float] = {g.name: g.value for g in quiz.given}
    for step in quiz.steps:
        names[step.name] = safe_eval(step.expr, names)
    return names[quiz.steps[-1].name]
