"""Small SymPy checks for agent-proposed mathematics.

SymPy is a verifier here, not a model-selection engine. Every public function
returns ``UNRESOLVED`` on conversion, complexity, or timeout failure rather
than turning inability to prove into a false result.

Argument-addressed checks (the entry points that pass ``worker_call``) are
memoized per process: one paper run re-verifies the same expression many
times, and each verification otherwise pays a fresh interpreter plus SymPy
import. Only definitive outcomes are stored, so ``UNRESOLVED`` — timeout,
worker crash, parse failure — is recomputed instead of being frozen into a
result. Set ``QIMEN_SYMBOLIC_CACHE=0`` to disable the memoization.
"""

from __future__ import annotations

import hashlib
import json
import multiprocessing
import os
import threading
import time
from functools import partial
from dataclasses import asdict, dataclass
from typing import Any, Callable, Mapping, Sequence


@dataclass(frozen=True)
class SymbolicCheck:
    check: str
    status: str
    message: str
    details: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _unresolved(check: str, message: str) -> SymbolicCheck:
    return SymbolicCheck(check, "UNRESOLVED", message, {})


_IN_WORKER = False

_CACHEABLE_STATUSES = frozenset({"VERIFIED", "DISPROVED", "CONDITIONAL"})
_CACHE_LIMIT = 512
_RESULT_CACHE: dict[str, SymbolicCheck] = {}
_RESULT_CACHE_LOCK = threading.Lock()


def _cache_enabled() -> bool:
    return os.environ.get("QIMEN_SYMBOLIC_CACHE", "1") != "0"


def _cache_key(check: str, worker_call: Any) -> str | None:
    """Address a deterministic check by its complete request; None when it has none."""
    if not worker_call or len(worker_call) != 2:
        return None
    name, arguments = worker_call
    try:
        payload = json.dumps(
            {"check": check, "name": name, "arguments": arguments},
            sort_keys=True,
            ensure_ascii=False,
            default=repr,
        )
    except (TypeError, ValueError):
        return None
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _cached(key: str | None) -> SymbolicCheck | None:
    if key is None:
        return None
    with _RESULT_CACHE_LOCK:
        return _RESULT_CACHE.get(key)


def _remember(key: str | None, result: SymbolicCheck) -> None:
    """Store only definitive outcomes; an unfinished check is never a cached pass."""
    if key is None or result.status not in _CACHEABLE_STATUSES:
        return
    with _RESULT_CACHE_LOCK:
        if len(_RESULT_CACHE) >= _CACHE_LIMIT:
            _RESULT_CACHE.clear()
        _RESULT_CACHE[key] = result


def _worker_main(connection, operation):
    global _IN_WORKER
    _IN_WORKER = True
    try:
        try:
            import sympy  # noqa: F401
            import sympy.calculus.util  # noqa: F401
        except Exception:
            pass
        connection.send("ready")
        connection.send(operation())
    except Exception as exc:
        connection.send(("error", type(exc).__name__ + ": " + str(exc)))
    finally:
        connection.close()


def _invoke_symbolic(name, arguments):
    return globals()[name](**arguments)


def _run_guarded(
    check: str,
    operation: Callable[[], SymbolicCheck],
    timeout_seconds: float,
    *,
    worker_call=None,
) -> SymbolicCheck:
    if _IN_WORKER:
        try:
            return operation()
        except Exception as exc:
            return _unresolved(check, f"{type(exc).__name__}: {exc}")
    key = _cache_key(check, worker_call) if _cache_enabled() else None
    memo = _cached(key)
    if memo is not None:
        return memo
    # Spawn/import has its own bounded startup wait; parsing and calculation
    # share the requested budget after the worker is ready.
    startup_seconds = 25.0
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    target = partial(_invoke_symbolic, *worker_call) if worker_call else operation
    process = context.Process(target=_worker_main, args=(sender, target))
    try:
        process.start()
        sender.close()
        ready = receiver.poll(startup_seconds) and receiver.recv() == "ready"
        deadline = time.monotonic() + (max(0.01, float(timeout_seconds)) if ready else 0.0)
        result = None
        has_result = False
        if ready and receiver.poll(max(0.0, deadline - time.monotonic())):
            try:
                result = receiver.recv()
                has_result = True
            except EOFError:
                pass
        join_budget = 3.0 if has_result else max(0.0, deadline - time.monotonic())
        process.join(join_budget)
        if process.is_alive():
            process.terminate()
            process.join(1.0)
            if process.is_alive():
                process.kill()
                process.join(1.0)
            if process.is_alive():
                raise RuntimeError("SYMBOLIC_WORKER_TERMINATION_FAILED")
            if not has_result:
                msg = (
                    f"symbolic check exceeded {timeout_seconds:g}s"
                    if ready
                    else f"symbolic worker startup exceeded {startup_seconds:g}s"
                )
                return SymbolicCheck(check, "UNRESOLVED", msg,
                    {"worker_pid": process.pid, "worker_exited": True,
                     "worker_exitcode": process.exitcode})
        if isinstance(result, SymbolicCheck):
            _remember(key, result)
            return result
        return _unresolved(check, result[1] if isinstance(result, tuple)
                           else f"symbolic worker exited with code {process.exitcode}")
    finally:
        if process.pid is not None and process.is_alive():
            process.kill()
            process.join()
        receiver.close()
        sender.close()
        if process.pid is not None:
            process.close()


def _locals(assumptions: Mapping[str, Any] | None) -> dict[str, Any]:
    import sympy as sp

    supported = {
        "real",
        "positive",
        "negative",
        "nonzero",
        "nonnegative",
        "nonpositive",
        "integer",
    }
    # Default coordinates preserve the existing no-assumptions API. Other names require declarations.
    symbols: dict[str, Any] = {name: sp.Symbol(name) for name in ("x", "y", "z", "t")}
    for name, raw in (assumptions or {}).items():
        labels = [raw] if isinstance(raw, str) else list(raw)
        flags = {str(label): True for label in labels if str(label) in supported}
        symbols[str(name)] = sp.Symbol(str(name), **flags)
    return symbols


def _parse_math(expression: str, local_symbols: Mapping[str, Any], max_operations: int) -> Any:
    """Validate the complete mathematical grammar before constructing any SymPy node."""
    import ast
    import io
    import math
    import tokenize

    if not isinstance(expression, str) or len(expression) > 16_384:
        raise ValueError("SYMBOLIC_RESOURCE_LIMIT:text_length")
    for token in tokenize.generate_tokens(io.StringIO(expression).readline):
        if token.type == tokenize.NUMBER and sum(c.isdigit() for c in token.string) > 128:
            raise ValueError("SYMBOLIC_RESOURCE_LIMIT:numeric_digits")
    try:
        tree = ast.parse(expression, mode="eval")
    except (RecursionError, MemoryError) as exc:
        raise ValueError("SYMBOLIC_RESOURCE_LIMIT:syntax_tree") from exc
    functions = {"sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh",
                 "tanh", "exp", "log", "sqrt", "Abs"}
    constants = {"pi", "E"}
    nodes = list(ast.walk(tree))
    if len(nodes) > min(8_000, 4 * max_operations + 4):
        raise ValueError("SYMBOLIC_RESOURCE_LIMIT:node_count")
    allowed = (ast.Expression, ast.Constant, ast.Name, ast.Load, ast.BinOp,
               ast.UnaryOp, ast.Call, ast.Add, ast.Sub, ast.Mult, ast.Div,
               ast.Pow, ast.UAdd, ast.USub)
    operations = 0
    for node in nodes:
        if not isinstance(node, allowed):
            raise ValueError("INVALID_MATH_SYNTAX:" + type(node).__name__)
        if isinstance(node, ast.Constant):
            if type(node.value) not in (int, float):
                raise ValueError("INVALID_MATH_LITERAL")
            if isinstance(node.value, float) and not math.isfinite(node.value):
                raise ValueError("SYMBOLIC_RESOURCE_LIMIT:numeric_magnitude")
        if isinstance(node, ast.Name) and node.id not in local_symbols and node.id not in constants | functions:
            raise ValueError("UNDECLARED_MATH_NAME:" + node.id)
        if isinstance(node, ast.Call):
            if (not isinstance(node.func, ast.Name) or node.func.id not in functions
                    or node.keywords or len(node.args) != 1):
                raise ValueError("INVALID_MATH_CALL")
        if isinstance(node, (ast.BinOp, ast.UnaryOp, ast.Call)):
            operations += 1
    if operations > max_operations:
        raise ValueError("SYMBOLIC_RESOURCE_LIMIT:operation_count")

    import sympy as sp

    def build(node):
        if isinstance(node, ast.Expression):
            return build(node.body)
        if isinstance(node, ast.Constant):
            return sp.Integer(node.value) if type(node.value) is int else sp.Float(node.value)
        if isinstance(node, ast.Name):
            if node.id in local_symbols:
                return local_symbols[node.id]
            if node.id in constants:
                return {"pi": sp.pi, "E": sp.E}[node.id]
            raise ValueError("MATH_FUNCTION_REQUIRES_CALL:" + node.id)
        if isinstance(node, ast.UnaryOp):
            value = build(node.operand)
            return value if isinstance(node.op, ast.UAdd) else sp.Mul(-1, value, evaluate=False)
        if isinstance(node, ast.Call):
            return getattr(sp, node.func.id)(build(node.args[0]), evaluate=False)
        left, right = build(node.left), build(node.right)
        if isinstance(node.op, ast.Add):
            return sp.Add(left, right, evaluate=False)
        if isinstance(node.op, ast.Sub):
            return sp.Add(left, sp.Mul(-1, right, evaluate=False), evaluate=False)
        if isinstance(node.op, ast.Mult):
            return sp.Mul(left, right, evaluate=False)
        if isinstance(node.op, ast.Div):
            return sp.Mul(left, sp.Pow(right, -1, evaluate=False), evaluate=False)
        return sp.Pow(left, right, evaluate=False)
    return build(tree)


def _parse(expression: str, local_symbols: Mapping[str, Any], max_operations: int) -> Any:
    return _parse_math(expression, local_symbols, max_operations)


def _parse_unevaluated(expression: str, local_symbols: Mapping[str, Any]) -> Any:
    return _parse_math(expression, local_symbols, 2_000)


def _denominator_bases(expression: Any) -> tuple[Any, ...]:
    import sympy as sp

    bases: list[Any] = []

    def walk(node: Any) -> None:
        if node is None or getattr(node, "is_Atom", False):
            return
        if getattr(node, "is_Pow", False):
            base, exponent = node.args
            exp_simplified = sp.simplify(exponent)
            if getattr(exp_simplified, "is_Number", False) and exp_simplified < 0:
                bases.append(base)
            walk(base)
            walk(exponent)
            return
        if getattr(node, "func", None) == sp.tan and len(getattr(node, "args", ())) == 1:
            bases.append(sp.cos(node.args[0]))
        for argument in getattr(node, "args", ()):
            walk(argument)

    walk(expression)
    denominator = sp.denom(sp.together(expression))
    if denominator != 1:
        bases.append(denominator)
    return tuple(bases)


def _log_arguments(expression: Any) -> tuple[Any, ...]:
    import sympy as sp

    arguments: list[Any] = []

    def walk(node: Any) -> None:
        if node is None or getattr(node, "is_Atom", False):
            return
        if getattr(node, "func", None) == sp.log and len(getattr(node, "args", ())) == 1:
            arguments.append(node.args[0])
        for child in getattr(node, "args", ()):
            walk(child)

    walk(expression)
    return tuple(arguments)


def _exclusions_from_bases(bases: tuple[Any, ...]) -> tuple[str, ...]:
    import sympy as sp

    conditions: list[str] = []
    for raw_base in bases:
        base = sp.simplify(raw_base)
        if getattr(base, "is_nonzero", None) is True:
            continue
        factors = list(sp.Mul.make_args(sp.factor(base))) or [base]
        for factor in factors:
            if getattr(factor, "is_Number", False):
                if factor == 0:
                    conditions.append("denominator != 0")
                continue
            if getattr(factor, "is_nonzero", None) is True:
                continue
            symbols = sorted(getattr(factor, "free_symbols", ()), key=str)
            if not symbols:
                if factor == 0:
                    conditions.append("denominator != 0")
                continue
            if len(symbols) == 1:
                sym = symbols[0]
                zeros = sp.solveset(factor, sym, domain=sp.S.Reals)
                if zeros is sp.S.EmptySet or zeros == sp.EmptySet:
                    continue
                if getattr(zeros, "is_FiniteSet", False):
                    for zero in zeros:
                        if sp.Eq(sym, zero) is sp.false:
                            continue
                        conditions.append(f"{sym} != {zero}")
                else:
                    conditions.append(f"{factor} != 0")
            else:
                real_subs = {
                    sym: sp.Symbol(sym.name, real=True)
                    for sym in symbols
                    if sym.is_real is not True
                }
                real_factor = factor.subs(real_subs) if real_subs else factor
                if (
                    getattr(real_factor, "is_nonzero", None) is True
                    or getattr(real_factor, "is_positive", None) is True
                    or getattr(real_factor, "is_negative", None) is True
                ):
                    continue
                conditions.append(f"{factor} != 0")
    return tuple(dict.fromkeys(conditions))


def _domain_exclusions(*expressions: Any) -> tuple[str, ...]:
    import sympy as sp

    conditions: list[str] = []
    for expression in expressions:
        if expression is None:
            continue
        conditions.extend(_exclusions_from_bases(_denominator_bases(expression)))
        for arg in _log_arguments(expression):
            simplified_arg = sp.simplify(arg)
            if getattr(simplified_arg, "is_positive", None) is True:
                continue
            conditions.append(f"{simplified_arg} > 0")
    return tuple(dict.fromkeys(conditions))


def _poles_on_interval(expression: Any, symbol: Any, lower: Any, upper: Any) -> Any:
    import sympy as sp

    interval = sp.Interval(lower, upper)
    poles: list[Any] = []
    for base in _denominator_bases(expression):
        zeros = sp.solveset(base, symbol, domain=interval)
        if zeros is sp.S.EmptySet or zeros == sp.EmptySet:
            continue
        poles.append(zeros)
    if not poles:
        return sp.S.EmptySet
    found = poles[0]
    for extra in poles[1:]:
        found = found.union(extra)
    return found


def _equivalence(
    expression_a: Any,
    expression_b: Any,
    *,
    max_operations: int,
) -> tuple[str, Any]:
    import sympy as sp

    difference = expression_a - expression_b
    if int(sp.count_ops(difference, visual=False)) > max_operations:
        raise ValueError("difference exceeds symbolic complexity limit")
    transforms = (
        lambda value: sp.expand(value),
        lambda value: sp.factor(value),
        lambda value: sp.cancel(value),
        lambda value: sp.together(value),
        lambda value: sp.trigsimp(value),
        lambda value: sp.simplify(value),
    )
    candidate = difference
    for transform in transforms:
        candidate = transform(candidate)
        if candidate == 0 or candidate.is_zero is True:
            return "VERIFIED", candidate
        if int(sp.count_ops(candidate, visual=False)) > max_operations:
            raise ValueError("symbolic transform exceeded complexity limit")
    equality = candidate.equals(0)
    if equality is True:
        return "VERIFIED", candidate
    if equality is False:
        return "DISPROVED", candidate
    return "UNRESOLVED", candidate


def verify_equivalence(
    expression_a: str,
    expression_b: str,
    *,
    assumptions: Mapping[str, Any] | None = None,
    timeout_seconds: float = 2.0,
    max_operations: int = 2_000,
) -> SymbolicCheck:
    """Check whether two expressions are symbolically equivalent."""

    def operation() -> SymbolicCheck:
        symbols = _locals(assumptions)
        left = _parse(expression_a, symbols, max_operations)
        right = _parse(expression_b, symbols, max_operations)
        status, difference = _equivalence(
            left,
            right,
            max_operations=max_operations,
        )
        trees = [left, right]
        for raw in (expression_a, expression_b):
            try:
                trees.append(_parse_unevaluated(raw, symbols))
            except Exception:
                continue
        exclusions = _domain_exclusions(*trees)
        if status == "VERIFIED" and exclusions:
            status = "CONDITIONAL"
        return SymbolicCheck(
            "SYMBOLIC_EQUIVALENCE",
            status,
            (
                "expressions are equivalent on the restricted domain"
                if status == "CONDITIONAL"
                else "expressions are equivalent"
                if status == "VERIFIED"
                else "equivalence was not verified"
            ),
            {"difference": str(difference), "domain_exclusions": list(exclusions)},
        )

    return _run_guarded("SYMBOLIC_EQUIVALENCE", operation, timeout_seconds,
                        worker_call=("verify_equivalence", {'expression_a': expression_a, 'expression_b': expression_b, 'assumptions': assumptions, 'timeout_seconds': timeout_seconds, 'max_operations': max_operations}))


def verify_derivative(
    expression: str,
    variable: str,
    proposed_derivative: str,
    *,
    order: int = 1,
    assumptions: Mapping[str, Any] | None = None,
    timeout_seconds: float = 2.0,
    max_operations: int = 2_000,
) -> SymbolicCheck:
    """Differentiate independently, then compare with an agent derivation."""
    if order not in {1, 2}:
        return _unresolved("DERIVATIVE_CHECK", "only first and second derivatives are supported")

    def operation() -> SymbolicCheck:
        import sympy as sp

        symbols = _locals(assumptions)
        symbol = symbols.get(variable, sp.Symbol(variable, real=True))
        symbols = {**symbols, variable: symbol}
        source = _parse(expression, symbols, max_operations)
        proposed = _parse(proposed_derivative, symbols, max_operations)
        actual = sp.diff(source, symbol, order)
        status, difference = _equivalence(
            actual,
            proposed,
            max_operations=max_operations,
        )
        return SymbolicCheck(
            "DERIVATIVE_CHECK",
            status,
            "proposed derivative matches SymPy" if status == "VERIFIED" else "proposed derivative does not match",
            {
                "order": order,
                "sympy_derivative": str(actual),
                "difference": str(difference),
            },
        )

    return _run_guarded("DERIVATIVE_CHECK", operation, timeout_seconds,
                        worker_call=("verify_derivative", {'expression': expression, 'variable': variable, 'proposed_derivative': proposed_derivative, 'order': order, 'assumptions': assumptions, 'timeout_seconds': timeout_seconds, 'max_operations': max_operations}))


def verify_equation_solution(
    equation_residuals: Sequence[str],
    candidate: Mapping[str, Any],
    *,
    assumptions: Mapping[str, Any] | None = None,
    tolerance: float = 1e-10,
    timeout_seconds: float = 2.0,
    max_operations: int = 2_000,
) -> SymbolicCheck:
    """Back-substitute a candidate into original equations expressed as ``lhs-rhs``."""

    def operation() -> SymbolicCheck:
        import sympy as sp

        symbols = _locals(assumptions)
        for name in candidate:
            symbols.setdefault(str(name), sp.Symbol(str(name), real=True))
        substitutions = {
            symbols[str(name)]: _parse(str(value), symbols, max_operations) for name, value in candidate.items()
        }
        residual_values: list[str] = []
        maximum = 0.0
        for text in equation_residuals:
            original = _parse_unevaluated(text, symbols)
            for denominator in _denominator_bases(original):
                denominator_value = sp.simplify(denominator.subs(substitutions))
                details = {
                    "equation": text,
                    "domain_condition": f"{denominator} != 0",
                    "value": str(denominator_value),
                }
                if denominator_value.is_zero is True:
                    return SymbolicCheck(
                        "EQUATION_SOLUTION_CHECK",
                        "DISPROVED",
                        "candidate violates an original denominator restriction",
                        details,
                    )
                if denominator_value.is_zero is None or denominator_value.is_finite is not True:
                    return SymbolicCheck(
                        "EQUATION_SOLUTION_CHECK",
                        "UNRESOLVED",
                        "original denominator domain could not be established",
                        details,
                    )
            for log_arg in _log_arguments(original):
                arg_value = sp.simplify(log_arg.subs(substitutions))
                if arg_value.is_zero is True or arg_value.is_negative is True or arg_value.is_real is False:
                    return SymbolicCheck(
                        "EQUATION_SOLUTION_CHECK",
                        "DISPROVED",
                        "candidate leaves the real finite domain",
                        {"equation": text, "domain_condition": f"{log_arg} > 0", "value": str(arg_value)},
                    )
                if arg_value.is_positive is None or arg_value.is_finite is not True:
                    return SymbolicCheck(
                        "EQUATION_SOLUTION_CHECK",
                        "UNRESOLVED",
                        "original logarithm domain could not be established",
                        {"equation": text, "domain_condition": f"{log_arg} > 0", "value": str(arg_value)},
                    )
            residual = _parse(text, symbols, max_operations)
            value = sp.simplify(residual.subs(substitutions))
            residual_values.append(str(value))
            if value.has(sp.nan, sp.zoo, sp.oo, -sp.oo) or value.is_real is False:
                return SymbolicCheck(
                    "EQUATION_SOLUTION_CHECK",
                    "DISPROVED",
                    "candidate leaves the real finite domain",
                    {"equation": text, "value": str(value)},
                )
            if value == 0 or value.is_zero is True:
                continue
            if value.is_number:
                maximum = max(maximum, abs(float(sp.N(value))))
                continue
            return SymbolicCheck(
                "EQUATION_SOLUTION_CHECK",
                "UNRESOLVED",
                "back-substitution retained unresolved symbols",
                {"equation": text, "value": str(value)},
            )
        status = "VERIFIED" if maximum <= tolerance else "DISPROVED"
        return SymbolicCheck(
            "EQUATION_SOLUTION_CHECK",
            status,
            "candidate satisfies original equations" if status == "VERIFIED" else "candidate is an extraneous or inaccurate root",
            {"maximum_residual": maximum, "residuals": residual_values},
        )

    return _run_guarded("EQUATION_SOLUTION_CHECK", operation, timeout_seconds,
                        worker_call=("verify_equation_solution", {'equation_residuals': equation_residuals, 'candidate': candidate, 'assumptions': assumptions, 'tolerance': tolerance, 'timeout_seconds': timeout_seconds, 'max_operations': max_operations}))


def support_monotonicity(
    expression: str,
    variable: str,
    interval: tuple[Any, Any],
    *,
    direction: str,
    assumptions: Mapping[str, Any] | None = None,
    timeout_seconds: float = 2.0,
    max_operations: int = 2_000,
) -> SymbolicCheck:
    """Try to support a user-supplied monotonicity claim on one interval."""
    if direction not in {"nondecreasing", "nonincreasing"}:
        return _unresolved("MONOTONICITY_SUPPORT", "unsupported monotonicity direction")

    def operation() -> SymbolicCheck:
        import sympy as sp
        from sympy.calculus.util import continuous_domain

        raw_assumptions = dict(assumptions or {})
        existing = raw_assumptions.get(variable)
        if existing is not None:
            labels = [existing] if isinstance(existing, str) else list(existing)
            if "real" not in labels:
                labels.append("real")
            raw_assumptions[variable] = labels
        else:
            raw_assumptions[variable] = ["real"]
        symbols = _locals(raw_assumptions)
        symbol = symbols[variable]
        source = _parse(expression, symbols, max_operations)
        derivative = sp.simplify(sp.diff(source, symbol))
        lower = _parse(str(interval[0]), symbols, max_operations)
        upper = _parse(str(interval[1]), symbols, max_operations)
        span = sp.simplify(upper - lower)
        if (
            lower.is_real is False
            or upper.is_real is False
            or getattr(span, "is_negative", None) is True
            or getattr(span, "is_zero", None) is True
        ):
            return SymbolicCheck(
                "MONOTONICITY_SUPPORT",
                "UNRESOLVED",
                "proposed interval is empty, inverted, or non-real",
                {"lower": str(lower), "upper": str(upper)},
            )
        target_interval = sp.Interval(lower, upper)
        if target_interval is sp.S.EmptySet or target_interval == sp.EmptySet:
            return SymbolicCheck(
                "MONOTONICITY_SUPPORT",
                "UNRESOLVED",
                "proposed interval is empty, inverted, or non-real",
                {"lower": str(lower), "upper": str(upper)},
            )
        trees = [source]
        domain_analysis_error: str | None = None
        try:
            trees.append(_parse_unevaluated(expression, symbols))
        except (ValueError, RecursionError, MemoryError) as exc:
            # This tree feeds the domain and singularity analysis. Dropping it
            # silently would let a support claim rest on an unchecked domain,
            # so the failure travels with the result instead of disappearing.
            domain_analysis_error = f"{type(exc).__name__}: {exc}"
        poles = sp.S.EmptySet
        for tree in trees:
            poles = poles.union(_poles_on_interval(tree, symbol, lower, upper))
        if poles is not sp.S.EmptySet and poles != sp.EmptySet:
            return SymbolicCheck(
                "MONOTONICITY_SUPPORT",
                "UNRESOLVED",
                "interval contains singularities or is not a connected domain of the expression",
                {
                    "derivative": str(derivative),
                    "singularities": str(poles),
                    "original_domain": str(target_interval),
                    "domain_exclusions": list(_domain_exclusions(*trees)),
                },
            )
        try:
            cont_domain = continuous_domain(source.doit(), symbol, target_interval)
            domain_covers = target_interval.is_subset(cont_domain)
        except Exception as exc:
            cont_domain = None
            domain_covers = None
            domain_analysis_error = domain_analysis_error or f"{type(exc).__name__}: {exc}"
        if domain_covers is not True:
            return SymbolicCheck(
                "MONOTONICITY_SUPPORT",
                "UNRESOLVED",
                "expression is not continuous and real-valued across the entire proposed interval",
                {
                    "derivative": str(derivative),
                    "continuous_domain": str(cont_domain),
                    "proposed_interval": str(target_interval),
                    "domain_exclusions": list(_domain_exclusions(*trees)),
                },
            )
        wrong_sign = derivative < 0 if direction == "nondecreasing" else derivative > 0
        violation = sp.reduce_inequalities(
            [symbol >= lower, symbol <= upper, wrong_sign],
            symbol,
        )
        if violation is sp.false or violation == False:  # noqa: E712
            status = "SUPPORTED"
        elif violation is sp.true or violation == True:  # noqa: E712
            status = "CONTRADICTED"
        elif getattr(violation, "is_Boolean", False):
            status = "CONTRADICTED"
        else:
            status = "UNRESOLVED"
        details = {"derivative": str(derivative), "violating_set": str(violation)}
        message = "derivative sign was checked on the proposed interval"
        if domain_analysis_error is not None:
            details["domain_analysis_error"] = domain_analysis_error
            if status == "SUPPORTED":
                status = "UNRESOLVED"
                message = ("the expression could not be re-parsed for domain and "
                           "singularity analysis")
        return SymbolicCheck(
            "MONOTONICITY_SUPPORT",
            status,
            message,
            details,
        )

    return _run_guarded("MONOTONICITY_SUPPORT", operation, timeout_seconds,
                        worker_call=("support_monotonicity", {'expression': expression, 'variable': variable, 'interval': interval, 'direction': direction, 'assumptions': assumptions, 'timeout_seconds': timeout_seconds, 'max_operations': max_operations}))
