"""
Krīya Safe AST Calculator.
Provides secure mathematical expression evaluation without arbitrary code execution.
"""

import ast
import math
import operator
import logging
from typing import Dict, Any

logger = logging.getLogger(__name__)

_SAFE_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

_SAFE_FUNCTIONS = {
    "sqrt": math.sqrt,
    "pow": math.pow,
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "floor": math.floor,
    "ceil": math.ceil,
}

_SAFE_CONSTANTS = {
    "pi": math.pi,
    "e": math.e,
}


def _eval_ast_node(node: ast.AST) -> Any:
    """Recursively evaluate a node in an AST math expression."""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return node.value
        raise ValueError(f"Unsupported constant type: {type(node.value).__name__}")
    elif isinstance(node, ast.BinOp):
        op_type = type(node.op)
        if op_type not in _SAFE_OPERATORS:
            raise ValueError(f"Unsupported binary operator: {op_type.__name__}")
        left = _eval_ast_node(node.left)
        right = _eval_ast_node(node.right)
        return _SAFE_OPERATORS[op_type](left, right)
    elif isinstance(node, ast.UnaryOp):
        op_type = type(node.op)
        if op_type not in _SAFE_OPERATORS:
            raise ValueError(f"Unsupported unary operator: {op_type.__name__}")
        operand = _eval_ast_node(node.operand)
        return _SAFE_OPERATORS[op_type](operand)
    elif isinstance(node, ast.Name):
        if node.id in _SAFE_CONSTANTS:
            return _SAFE_CONSTANTS[node.id]
        raise ValueError(f"Unknown constant or variable: '{node.id}'")
    elif isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id in _SAFE_FUNCTIONS:
            func = _SAFE_FUNCTIONS[node.func.id]
            args = [_eval_ast_node(a) for a in node.args]
            return func(*args)
        raise ValueError("Arbitrary function calls are forbidden in Krīya calculator.")
    else:
        raise ValueError(f"Unsupported syntax expression element: {type(node).__name__}")


def calculator(expression: str) -> Dict[str, Any]:
    """
    Safely evaluate a mathematical expression using AST parsing.
    Prevents arbitrary code execution, builtins, and side effects.
    """
    clean_expr = str(expression).strip()
    if not clean_expr:
        return {"error": "Expression cannot be empty.", "status": "error"}

    try:
        tree = ast.parse(clean_expr, mode="eval")
        result = _eval_ast_node(tree.body)

        if isinstance(result, float) and abs(result - round(result)) < 1e-12:
            result = int(round(result))

        return {
            "expression": clean_expr,
            "result": result,
            "status": "success",
        }
    except ZeroDivisionError:
        return {"error": "Division by zero.", "expression": clean_expr, "status": "error"}
    except Exception as e:
        logger.warning(f"[Krīya Calculator] Failed to evaluate '{clean_expr}': {e}")
        return {"error": f"Calculation error: {str(e)}", "expression": clean_expr, "status": "error"}
