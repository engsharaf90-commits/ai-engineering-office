"""Safe, auditable arithmetic for engineering/commercial calculations.

Agents must use this instead of doing arithmetic "in their head", so that every computed number is reproducible
from recorded inputs. Only numeric literals, named variables, + - * / ** %, parentheses and a whitelist of math
functions are accepted.
"""
from __future__ import annotations

import ast
import math
import operator
from typing import Any

_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}
_UN = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {"sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "asin": math.asin,
          "acos": math.acos, "atan": math.atan, "radians": math.radians, "degrees": math.degrees, "log": math.log,
          "log10": math.log10, "exp": math.exp, "abs": abs, "min": min, "max": max, "round": round,
          "ceil": math.ceil, "floor": math.floor, "sum": lambda *a: sum(a)}
_CONSTS = {"pi": math.pi, "e": math.e}


class CalcError(ValueError):
    pass


def evaluate(expression: str, variables: dict[str, float] | None = None) -> float:
    variables = variables or {}
    if len(expression) > 2000:
        raise CalcError("expression too long")
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise CalcError(f"syntax error: {exc.msg}") from exc

    def ev(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise CalcError("exponent too large")
            return _BIN[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UN:
            return _UN[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Name):
            if node.id in variables:
                return float(variables[node.id])
            if node.id in _CONSTS:
                return _CONSTS[node.id]
            raise CalcError(f"unknown variable '{node.id}' — every input must be declared with its source")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
            return _FUNCS[node.func.id](*[ev(a) for a in node.args])
        raise CalcError(f"unsupported expression element: {type(node).__name__}")

    try:
        result = ev(tree)
    except ZeroDivisionError as exc:
        raise CalcError("division by zero") from exc
    return float(result)
