"""Small real synthetic computations; never promotes a research paper to submission ready."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .core.io import digest, file_hash
from .runtime.discovery import ensure_perl_on_process_path
from .runtime.resources import ResourceLocationError, bundle_resource, locate_bundle_root


def run(output: Path, *, root: Path | None = None) -> dict[str, Any]:
    """Execute synthetic core-hash, LP solver, validation, symbolic math, schema, figure, DOCX, and optional PDF checks."""
    import jsonschema
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    import pandas as pd
    import sympy
    from docx import Document

    from .optimization import (
        ConstraintSense, DecisionVariable, LinearConstraint, LinearExpression,
        LinearObjective, ObjectiveSense, OptimizationProblem, solve_lp_milp, validate_solution,
    )

    output.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {}
    if root is not None:
        bundle: Path | None = locate_bundle_root(root)
    else:
        try:
            bundle = locate_bundle_root()
        except ResourceLocationError:
            bundle = None

    sample = output / "core-hash.txt"
    sample.write_text("qimen-2.0.0-smoke\n", encoding="utf-8")
    assert len(file_hash(sample)) == 64 and len(digest({"ok": True})) == 64
    if bundle is not None:
        skills = sorted(p.parent.name for p in (bundle / ".agents/skills").glob("*/SKILL.md"))
        assert skills and all(s.startswith("qimen-") for s in skills)
        result["SKILL_COUNT"] = len(skills)
    else:
        result["INSTALL_MODE"] = "wheel"
    result["CORE_IO"] = "PASS"

    prob = OptimizationProblem(
        name="synthetic-public-smoke",
        variables=[DecisionVariable("x", lower_bound=0.0, unit="unit")],
        objectives=[LinearObjective("cost", LinearExpression({"x": 1.0}), ObjectiveSense.MINIMIZE, unit="unit")],
        constraints=[LinearConstraint("demand", LinearExpression({"x": 1.0}), ConstraintSense.GREATER_EQUAL, 2.0, unit="unit")],
    )
    sol = solve_lp_milp(prob)
    assert abs(sol.values["x"] - 2.0) < 1e-8 and sol.feasible
    assert validate_solution(prob, sol.values, reported_objective=sol.objective_value).feasible
    result["MODELING"] = "PASS"
    assert not validate_solution(prob, {"x": 0.0}).feasible
    result["VALIDATION"] = "PASS"

    x = sympy.Symbol("x")
    assert sympy.diff(x * x, x) == 2 * x
    result["SYMBOLIC_MATH"] = "PASS"

    sdir = bundle_resource("schemas", bundle_root=bundle)
    sfiles = sorted(sdir.glob("*.json"))
    assert sfiles, f"No JSON schemas found under {sdir}"
    for sf in sfiles:
        jsonschema.Draft202012Validator.check_schema(json.loads(sf.read_text(encoding="utf-8")))
    result["SCHEMAS"] = "PASS"

    vals = np.array([1.0, 2.0, 3.0])
    pd.DataFrame({"x": vals, "y": vals**2}).to_csv(output / "synthetic.csv", index=False)
    fig, ax = plt.subplots()
    ax.plot(vals, vals**2)
    ax.set(xlabel="Synthetic x", ylabel="Synthetic y")
    for ext in ("png", "svg", "pdf"):
        p = output / f"synthetic.{ext}"
        fig.savefig(p, dpi=300)
        assert p.stat().st_size > 100
    plt.close(fig)
    result["FIGURE"] = "PASS"

    doc = Document()
    doc.add_heading("QIMEN synthetic smoke", 0)
    doc.add_paragraph("Synthetic fixture: minimum x = 2 subject to x >= 2. Not research evidence.")
    doc.save(output / "synthetic.docx")
    assert Document(output / "synthetic.docx").paragraphs[1].text.startswith("Synthetic fixture")
    result["DOCX"] = "PASS"

    ensure_perl_on_process_path()
    if all(shutil.which(t) for t in ("xelatex", "latexmk", "perl")):
        tex = output / "synthetic.tex"
        tex.write_text(r"\documentclass{ctexart}\begin{document}奇门合成验证：$\min x=2$，约束为 $x\geq2$。\end{document}", encoding="utf-8")
        proc = subprocess.run(["latexmk", "-xelatex", "-interaction=nonstopmode", "-halt-on-error", tex.name], cwd=output, capture_output=True, timeout=90)
        (output / "publication-build.log").write_bytes(proc.stdout + proc.stderr)
        assert proc.returncode == 0 and (output / "synthetic.pdf").read_bytes().startswith(b"%PDF")
        result["PUBLICATION"] = "PASS"
    else:
        result["PUBLICATION"] = "PARTIAL_MISSING_XELATEX_LATEXMK_PERL"

    meta = {"SKILL_COUNT", "INSTALL_MODE"}
    result["status"] = "PASS" if all(v == "PASS" for k, v in result.items() if k not in meta) else "PARTIAL"
    (output / "smoke.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="qimen smoke", description=__doc__)
    p.add_argument("--output-dir", type=Path); p.add_argument("--bundle-root", type=Path)
    args = p.parse_args(argv)
    if args.output_dir:
        rep = run(args.output_dir.resolve(), root=args.bundle_root)
    else:
        with tempfile.TemporaryDirectory(prefix="qimen-public-smoke-") as folder:
            rep = run(Path(folder), root=args.bundle_root)
    print(json.dumps(rep, indent=2, ensure_ascii=False))
    return 0
