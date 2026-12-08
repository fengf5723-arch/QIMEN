"""Small real synthetic computations; never promotes a research paper to submission ready."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .runtime.discovery import ensure_perl_on_process_path
from .runtime.resources import ResourceLocationError, bundle_resource, locate_bundle_root


def run(output: Path, *, root: Path | None = None) -> dict[str, Any]:
    """Execute synthetic solver, validation, symbolic math, schema, figure, DOCX, and optional PDF checks."""
    import jsonschema
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    import pandas as pd
    import sympy
    from docx import Document

    from .optimization.constraints import LinearConstraint
    from .optimization.expressions import LinearExpression
    from .optimization.objectives import LinearObjective
    from .optimization.problem import OptimizationProblem
    from .optimization.solvers.scipy_adapter import ScipyLinprogAdapter
    from .optimization.types import ConstraintSense, ObjectiveSense
    from .optimization.validation import validate_solution
    from .optimization.variables import DecisionVariable
    from .research_agent.dispatcher import default_action_registry
    from .research_agent.orchestrator import _ROUTES

    output.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {}

    bundle: Path | None
    if root is not None:
        bundle = locate_bundle_root(root)
    else:
        try:
            bundle = locate_bundle_root()
        except ResourceLocationError:
            bundle = None

    registry = default_action_registry()
    assert registry is not None

    if bundle is not None:
        skills = sorted(p.parent.name for p in (bundle / ".agents/skills").glob("*/SKILL.md"))
        manifest = json.loads((bundle / "CANONICAL_MANIFEST.json").read_text(encoding="utf-8"))
        assert skills == sorted(manifest["skills"]) and all(s.startswith("qimen-") for s in skills)
        result["SKILL_COUNT"] = len(skills)
        assert all(skill is None or skill in skills for skill, _ in _ROUTES.values())
    else:
        result["INSTALL_MODE"] = "wheel"
    result["ROUTER"] = "PASS"

    problem = OptimizationProblem(
        name="synthetic-public-smoke",
        question_id="Q1",
        task_type="linear_programming",
        variables=[DecisionVariable("x", lower_bound=0.0, unit="unit")],
        objectives=[LinearObjective("cost", LinearExpression({"x": 1.0}), ObjectiveSense.MINIMIZE, unit="unit")],
        constraints=[
            LinearConstraint("demand", LinearExpression({"x": 1.0}), ConstraintSense.GREATER_EQUAL, 2.0, unit="unit")
        ],
    )
    solution = ScipyLinprogAdapter().solve(problem, {})
    assert abs(solution.values["x"] - 2.0) < 1e-8
    validation = validate_solution(problem, solution.values, reported_objective=solution.objective_value)
    assert validation.feasible
    result["MODELING"] = "PASS"

    assert not validate_solution(problem, {"x": 0.0}).feasible
    result["VALIDATION"] = "PASS"

    x = sympy.Symbol("x")
    assert sympy.diff(x * x, x) == 2 * x
    result["SYMBOLIC_MATH"] = "PASS"

    schemas_dir = bundle_resource("schemas", bundle_root=bundle)
    schema_files = sorted(schemas_dir.glob("*.json"))
    assert schema_files, f"No JSON schemas found under {schemas_dir}"
    for schema in schema_files:
        jsonschema.Draft202012Validator.check_schema(json.loads(schema.read_text(encoding="utf-8")))
    result["SCHEMAS"] = "PASS"

    values = np.array([1.0, 2.0, 3.0])
    pd.DataFrame({"x": values, "y": values**2}).to_csv(output / "synthetic.csv", index=False)
    fig, ax = plt.subplots()
    ax.plot(values, values**2)
    ax.set(xlabel="Synthetic x", ylabel="Synthetic y")
    for suffix in ("png", "svg", "pdf"):
        path = output / f"synthetic.{suffix}"
        fig.savefig(path, dpi=300)
        assert path.stat().st_size > 100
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
        tex.write_text(
            r"\documentclass{ctexart}\begin{document}奇门合成验证：$\min x=2$，约束为 $x\geq2$。\end{document}",
            encoding="utf-8",
        )
        proc = subprocess.run(
            ["latexmk", "-xelatex", "-interaction=nonstopmode", "-halt-on-error", tex.name],
            cwd=output,
            capture_output=True,
            timeout=90,
        )
        (output / "publication-build.log").write_bytes(proc.stdout + proc.stderr)
        assert proc.returncode == 0, "Chinese PDF compile failed; see publication-build.log"
        assert (output / "synthetic.pdf").read_bytes().startswith(b"%PDF")
        result["PUBLICATION"] = "PASS"
    else:
        result["PUBLICATION"] = "PARTIAL_MISSING_XELATEX_LATEXMK_PERL"

    meta_keys = {"SKILL_COUNT", "INSTALL_MODE"}
    result["status"] = "PASS" if all(v == "PASS" for k, v in result.items() if k not in meta_keys) else "PARTIAL"
    (output / "smoke.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="qimen smoke", description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--bundle-root", type=Path)
    args = parser.parse_args(argv)
    if args.output_dir:
        report = run(args.output_dir.resolve(), root=args.bundle_root)
    else:
        with tempfile.TemporaryDirectory(prefix="qimen-public-smoke-") as folder:
            report = run(Path(folder), root=args.bundle_root)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0
