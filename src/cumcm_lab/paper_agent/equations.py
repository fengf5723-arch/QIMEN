"""Numbered equation registry.  Variables must be defined before use."""

from __future__ import annotations

import re
from typing import Any

from .io import write_json
from pathlib import Path


class EquationRegistry:
    def __init__(self) -> None:
        self._items: list[dict[str, Any]] = []
        self._symbols: dict[str, str] = {}
        self._missing: list[dict[str, str]] = []

    def record_missing(self, item: str, detail: str) -> None:
        self._missing.append({"item": item, "detail": detail})

    def define_symbol(self, symbol: str, meaning: str) -> None:
        if not symbol or not meaning:
            raise ValueError("SYMBOL_DEFINITION_REQUIRED")
        if symbol in self._symbols and self._symbols[symbol] != meaning:
            self.record_missing(symbol, "同名符号含义冲突")
            return
        self._symbols[symbol] = meaning

    def add(self, eq_id: str, latex: str, *, used_symbols: list[str], cited_in: list[str]) -> int:
        if any(item["id"] == eq_id for item in self._items):
            raise ValueError("DUPLICATE_EQUATION_ID:" + eq_id)
        missing = [name for name in used_symbols if name not in self._symbols]
        if missing:
            raise ValueError("SYMBOL_USED_BEFORE_DEFINITION:" + ",".join(missing))
        number = len(self._items) + 1
        self._items.append(
            {
                "id": eq_id,
                "number": number,
                "latex": latex,
                "used_symbols": list(used_symbols),
                "cited_in": list(cited_in),
            }
        )
        return number

    def cite(self, eq_id: str, section: str) -> str:
        for item in self._items:
            if item["id"] == eq_id:
                if section not in item["cited_in"]:
                    item["cited_in"].append(section)
                return f"({item['number']})"
        raise ValueError("UNKNOWN_EQUATION:" + eq_id)

    def uncited(self) -> list[str]:
        return [item["id"] for item in self._items if not item["cited_in"]]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "equations": list(self._items),
            "symbols": dict(self._symbols),
            "count": len(self._items),
            "uncited": self.uncited(),
            "missing": list(self._missing),
            "complete": not self._missing,
        }

    def dump(self, run_dir: Path) -> Path:
        path = Path(run_dir) / "paper" / "equation-registry.json"
        write_json(path, self.to_dict())
        return path


def registry_from_pack(pack: dict[str, Any]) -> EquationRegistry:
    registry = EquationRegistry()
    for item in list(pack.get("symbols") or []) + list((pack.get("formalization") or {}).get("symbols") or []):
        symbol = str(item.get("symbol") or "")
        meaning = str(item.get("meaning") or "")
        if symbol and meaning:
            registry.define_symbol(symbol, meaning)
        else:
            registry.record_missing(symbol or "symbol", "符号或定义缺失")
    defined = set(registry.to_dict()["symbols"])
    specs = pack.get("equations") or []
    from ..innovation_structure.derivation import geometry_physics, check_derivation_steps
    if geometry_physics(pack):
        checked = check_derivation_steps(specs)
        if not specs:
            registry.record_missing("equations", "几何/物理推导记录缺失")
        for spec in specs:
            receipt = checked[spec["id"]]
            if receipt["status"] != "VERIFIED":
                registry.record_missing(spec["id"], receipt.get("reason", "推导未通过"))
                continue
            # The checked expression itself is the typesetting source. No second
            # hand-written LaTeX formula is accepted for these derivation steps.
            from ..reasoning.symbolic_verifier import _parse_math, _locals
            from sympy import latex
            rendered = latex(_parse_math(spec["expression"], _locals(spec["derivation"]["domain"]), 128))
            registry.add(spec["id"], rendered,
                         used_symbols=spec["symbols"], cited_in=["model"])
        return registry
    if not specs and defined:
        registry.record_missing("equations", "未登记公式；草稿不能据此视为模型完整")
    for i, spec in enumerate(specs):
        eq_id, latex, used = spec.get("id"), spec.get("latex"), spec.get("symbols")
        missing = []
        if not eq_id:
            missing.append("公式 ID")
        if not isinstance(latex, str) or not latex.strip():
            missing.append("公式正文")
        if not isinstance(used, list):
            missing.append("符号使用声明")
        elif any(name not in defined for name in used):
            missing.append("未定义符号：" + ",".join(str(n) for n in used if n not in defined))
        if isinstance(latex, str) and latex.strip():
            # Known formatting operators have no symbol identity. Unsupported
            # LaTeX is explicitly unchecked; this is not a general parser.
            cleaned = re.sub(r"\\[\[\]{}|,;:%!]", " ", latex)
            commands = re.findall(r"\\([A-Za-z]+)", cleaned)
            allowed = KNOWN_LATEX_COMMANDS
            symbol_commands = {n for n in defined if re.fullmatch(r"[A-Za-z]+", n)}
            if any(c not in allowed | symbol_commands for c in commands):
                missing.append("\u516c\u5f0f\u8bed\u6cd5\u8d85\u51fa\u53ef\u6838\u67e5\u8303\u56f4")
            expression = re.sub(
                r"\\([A-Za-z]+)",
                lambda m: " " if m.group(1) in allowed else m.group(1),
                cleaned,
            )
            tokens = _extract_equation_tokens(expression)
            if isinstance(used, list):
                used_set = set(used)
                undeclared = sorted(t for t in tokens if not _token_covered(t, used_set))
                if undeclared:
                    missing.append("\u516c\u5f0f\u4e2d\u672a\u58f0\u660e\u7684\u7b26\u53f7\uff1a" + ",".join(undeclared))
            if re.search(r"[^A-Za-z0-9_{}\[\]\s.+*/=<>^(),|:;\-]", expression):
                missing.append("\u516c\u5f0f\u8bed\u6cd5\u8d85\u51fa\u53ef\u6838\u67e5\u8303\u56f4")
        if missing:
            registry.record_missing(str(eq_id or i), "\u3001".join(missing))
            continue
        registry.add(str(eq_id), latex, used_symbols=used, cited_in=["model"])
    return registry


KNOWN_LATEX_COMMANDS = {
    "frac", "dfrac", "tfrac", "sqrt", "cdot", "cdots", "dots", "ldots", "times",
    "le", "ge", "leq", "geq", "neq", "ne", "approx", "sim", "equiv", "propto",
    "pm", "mp", "left", "right", "bigl", "bigr", "Bigl", "Bigr",
    "sum", "prod", "int", "oint", "in", "notin", "subset", "subseteq", "cup", "cap",
    "min", "max", "sup", "inf", "arg", "argmin", "argmax", "lim",
    "exp", "log", "ln", "sin", "cos", "tan", "arcsin", "arccos", "arctan",
    "to", "rightarrow", "leftarrow", "Rightarrow", "Leftarrow", "mapsto",
    "infty", "partial", "nabla", "forall", "exists",
    "hat", "bar", "tilde", "vec", "dot", "ddot", "overline", "underline",
    "text", "mathrm", "mathbf", "mathcal", "mathbb", "boldsymbol",
    "quad", "qquad", "limits", "nolimits",
}

_NON_SYMBOL_WORDS = {"max", "min", "sup", "inf", "arg", "lim", "exp", "log", "ln", "sin", "cos", "tan", "sqrt", "s", "t"}


def _extract_equation_tokens(expression: str) -> set[str]:
    raw_tokens = set(re.findall(r"[A-Za-z]+(?:_\{?[A-Za-z0-9,]+\}?)?", expression))
    return {t.replace("{", "").replace("}", "") for t in raw_tokens} - _NON_SYMBOL_WORDS


def _token_covered(tok: str, declared: set[str]) -> bool:
    if tok in declared:
        return True
    if "_" in tok:
        base, sub = tok.split("_", 1)
        if base in declared:
            sub_parts = [p for p in re.split(r"[,]", sub) if p and not p.isdigit()]
            if not sub_parts or all(p in declared for p in sub_parts):
                return True
    return False



def default_b_task_registry() -> EquationRegistry:
    registry = EquationRegistry()
    registry.define_symbol("Omega", "半径 1800 m 的源分布圆盘")
    registry.define_symbol("R", "源域半径，题面 1800 m")
    registry.define_symbol("a", "骨架环半径")
    registry.define_symbol("S", "七点发现骨架")
    registry.define_symbol("P", "位置可行外包络")
    registry.define_symbol("W_i", "第 i 次测向楔")
    registry.define_symbol("C_20", "20 m 清除证书域")
    registry.define_symbol("rho", "最小包围半径")
    registry.define_symbol("T", "虚拟时间")
    registry.define_symbol("L", "累计移动距离")
    registry.define_symbol("D", "集合直径")
    registry.define_symbol("r", "未知接收半径")
    registry.define_symbol("theta", "测向角")
    registry.define_symbol("z_i", "第 i 次测向时的机器人位置")
    registry.add(
        "eq:diameter",
        r"D(P)=\sup_{x,y\in P}\|x-y\|",
        used_symbols=["D", "P"],
        cited_in=["derivation"],
    )
    registry.add(
        "eq:mec",
        r"\rho(P)=\inf\{\rho:P\subseteq \bar B(c,\rho)\ \text{for some}\ c\}",
        used_symbols=["rho", "P"],
        cited_in=["derivation"],
    )
    registry.add(
        "eq:jung",
        r"\rho(P)\le D(P)/\sqrt{3}",
        used_symbols=["rho", "P", "D"],
        cited_in=["model", "derivation", "results"],
    )
    registry.add(
        "eq:wedge_i",
        r"W_i=\{g:\lvert\mathrm{wrap}(\arg(g-z_i)-\theta_i)\rvert\le 1^{\circ}\}",
        used_symbols=["W_i", "theta"],
        cited_in=["model", "derivation"],
    )
    registry.add(
        "eq:radius",
        r"r\in[1000,1500]",
        used_symbols=["r"],
        cited_in=["problem", "model"],
    )
    registry.add(
        "eq:skeleton",
        r"S=\{(0,0)\}\cup\{a(\cos(k\pi/3),\sin(k\pi/3)):k=0,\ldots,5\}",
        used_symbols=["S", "a"],
        cited_in=["model_q3", "solve"],
    )
    registry.add(
        "eq:cover",
        r"h(a)=\max\{a/\sqrt{3},\sqrt{R^2+a^2-\sqrt{3}Ra}\}",
        used_symbols=["R", "a"],
        cited_in=["model_q3", "experiment"],
    )
    registry.add(
        "eq:wedge",
        r"P=\Omega\cap\bigcap_i W_i",
        used_symbols=["P", "Omega", "W_i"],
        cited_in=["model_q3"],
    )
    registry.add(
        "eq:clear",
        r"C_{20}(P)=\bigcap_{g\in P}\bar B(g,20),\quad C_{20}(P)\neq\emptyset\Leftrightarrow\rho(P)\le 20",
        used_symbols=["C_20", "P", "rho"],
        cited_in=["model_q3", "solve", "results"],
    )
    registry.add(
        "eq:time",
        r"T=L/5+5N_m+N_{sw}+5N_{ok}+3N_{fail}",
        used_symbols=["T", "L"],
        cited_in=["problem", "results", "abstract"],
    )
    return registry
