"""Bounded routine algebra assistance; results are proposals, never author adoption."""
from __future__ import annotations
import ast


def derive(expression: str, *, variable: str | None = None) -> dict:
    import sympy as sp
    if len(expression) > 2000:
        raise ValueError("EXPRESSION_TOO_LARGE")
    tree = ast.parse(expression, mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 200:
        raise ValueError("EXPRESSION_TOO_COMPLEX")
    def parse(node):
        if isinstance(node, ast.Name) and node.id.isidentifier() and not node.id.startswith('_'):
            return sp.Symbol(node.id, real=True)
        if isinstance(node, ast.Constant) and type(node.value) is int and abs(node.value) <= 1000000:
            return sp.Integer(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            return parse(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
        if isinstance(node, ast.BinOp):
            a = parse(node.left)
            if isinstance(node.op, ast.Pow):
                if not isinstance(node.right, ast.Constant) or type(node.right.value) is not int or not 0 <= node.right.value <= 12:
                    raise ValueError("ONLY_BOUNDED_NONNEGATIVE_INTEGER_POWERS")
                return a ** node.right.value
            b = parse(node.right)
            if isinstance(node.op, ast.Add): return a + b
            if isinstance(node.op, ast.Sub): return a - b
            if isinstance(node.op, ast.Mult): return a * b
        raise ValueError("ONLY_POLYNOMIAL_ARITHMETIC_SUPPORTED")
    value = parse(tree.body)
    expanded = sp.expand(value)
    if variable is not None and (not variable.isidentifier() or variable.startswith('_')):
        raise ValueError("INVALID_VARIABLE")
    derivative = sp.diff(expanded, sp.Symbol(variable, real=True)) if variable else None
    return {"input": expression, "domain": "实多项式；其他科学前提未核验", "expanded": str(expanded),
            "derivative": str(derivative) if derivative is not None else None,
            "steps": ["按分配律展开并合并同类项"] + (["对各幂项逐项使用幂函数求导法则"] if variable else []),
            "status": "ROUTINE_ALGEBRA_COMPLETED", "claim_adopted": False,
            "boundary": "此操作不证明输入模型适用、非多项式命题或研究结论。"}
