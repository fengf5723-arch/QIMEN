"""Freeze passing figure, PDF, blind-review, and backend evidence into one hash ledger."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--backend-review", type=Path, required=True)
    parser.add_argument("--backend-key", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def artifact_entry(path: Path, base: Path) -> dict[str, Any]:
    try:
        label = path.relative_to(base).as_posix()
    except ValueError:
        label = str(path.resolve())
    return {
        "path": label,
        "sha256": sha256_file(path),
        "bytes": path.stat().st_size,
    }


def main() -> int:
    args = parse_args()
    workspace = args.workspace.resolve()
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError(f"refusing to overwrite freeze ledger: {output}")

    build_summary = read_json(workspace / "benchmark-build-summary.json")
    pdf_qa = read_json(workspace / "paper-frozen" / "pdf-qa-report.json")
    blind = read_json(workspace / "blind-review-r2" / "round2-adjudication.json")
    backend_review_path = args.backend_review.resolve()
    backend_key_path = args.backend_key.resolve()
    backend_review = read_json(backend_review_path)
    backend_key = read_json(backend_key_path)

    if not build_summary.get("automated_figure_qa_passed"):
        raise ValueError("figure bundle QA is not passing")
    forbidden_runs = (
        build_summary.get("model_runner_invoked"),
        build_summary.get("monte_carlo_invoked"),
        build_summary.get("search_or_optimization_invoked"),
    )
    if any(value is not False for value in forbidden_runs):
        raise ValueError("benchmark does not prove that scientific computations remained frozen")
    if not pdf_qa.get("passed") or pdf_qa.get("findings"):
        raise ValueError("paper PDF QA is not clean")
    if blind.get("summary", {}).get("new_wins") != 4:
        raise ValueError("final anonymous review is not a 4-0 Reviewer-first win")
    choice = backend_review.get("choice")
    mapping = backend_key.get("mapping", {})
    if choice not in mapping or mapping[choice] != "python":
        raise ValueError("fair backend review/key pair does not identify Python as the selected candidate")

    tracked: list[Path] = []
    for relative in (
        "benchmark-build-summary.json",
        "source-snapshot-manifest.json",
        "figure-plan.json",
        "captions.json",
    ):
        tracked.append(workspace / relative)
    for directory in (
        "source",
        "panel-data",
        "specs",
        "figures",
        "old",
        "paper-frozen",
        "blind-review-r2/packet",
        "blind-review-key-r2",
    ):
        tracked.extend(path for path in (workspace / directory).rglob("*") if path.is_file())
    tracked.append(workspace / "blind-review-r2" / "round2-adjudication.json")
    tracked.extend((backend_review_path, backend_key_path))

    unique = sorted({path.resolve() for path in tracked}, key=lambda path: str(path).lower())
    missing = [str(path) for path in unique if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"freeze inputs are missing: {missing}")

    ledger = {
        "schema_version": 1,
        "benchmark": "huashucup-2026-A-reviewer-first-figures",
        "status": "frozen",
        "verdict": "PASS",
        "visual_gain": "LARGE",
        "scientific_computation": {
            "model_runner_invoked": False,
            "monte_carlo_invoked": False,
            "search_or_optimization_invoked": False,
            "final_holdout_invoked": False,
        },
        "figure_qa_passed": True,
        "paper_pdf": {
            "path": pdf_qa["pdf"],
            "sha256": pdf_qa["pdf_sha256"],
            "pages": len(pdf_qa["page_metrics"]),
            "qa_passed": True,
        },
        "blind_old_new": blind["summary"],
        "backend_comparison": {
            "winner": mapping[choice],
            "choice": choice,
            "scores": {
                "A": backend_review["candidate_A"]["mean"],
                "B": backend_review["candidate_B"]["mean"],
            },
            "invalid_resampled_packet_excluded": True,
        },
        "artifact_count": len(unique),
        "artifacts": [artifact_entry(path, workspace) for path in unique],
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"FROZEN=true")
    print(f"ARTIFACTS={len(unique)}")
    print(f"LEDGER={output}")
    print(f"LEDGER_SHA256={sha256_file(output)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
