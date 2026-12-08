"""Public thesis entry point; no contest pipeline or installation is required."""
from __future__ import annotations
import argparse
import json
from pathlib import Path


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="thesis", description="工科与数学毕业论文：材料、推导、章节、证据与制作")
    sub = p.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init"); init.add_argument("--project", type=Path, required=True); init.add_argument("--type", choices=["engineering", "mathematics"], required=True)
    make = sub.add_parser("build"); make.add_argument("--project", type=Path, required=True); make.add_argument("--run-id"); make.add_argument("--sections", type=Path); make.add_argument("--no-render", action="store_true")
    for name in ("status", "stage"):
        cmd = sub.add_parser(name); cmd.add_argument("--project", type=Path, required=True)
    derive = sub.add_parser("derive"); derive.add_argument("--expression", required=True); derive.add_argument("--variable")
    for name in ("review-subject", "attach-review"):
        cmd = sub.add_parser(name); cmd.add_argument("--pack", type=Path, required=True); cmd.add_argument("--claim", required=True)
        cmd.add_argument("--kind", choices=["proof", "rewrite"], required=True); cmd.add_argument("--unit", type=Path)
        if name == "attach-review":
            cmd.add_argument("--review", type=Path, required=True); cmd.add_argument("--output", type=Path, required=True)
    sub.add_parser("nature-status")
    n = sub.add_parser("nature-handoff"); n.add_argument("--project", type=Path, required=True); n.add_argument("--capability", required=True)
    n = sub.add_parser("nature-import"); n.add_argument("--project", type=Path, required=True); n.add_argument("--handoff", required=True); n.add_argument("--result", type=Path, required=True); n.add_argument("--metadata", type=Path)
    a = p.parse_args(argv)
    from .workflow import initialize, build, status, stage, attach_review
    from ..paper_agent.project_pack import load_project_pack
    from ..paper_agent.evidence_freshness import scientific_review_subject, fingerprint
    try:
        if a.command == "init": result = initialize(a.project, a.type)
        elif a.command == "build": result = build(a.project, run_id=a.run_id, author_sections=a.sections, render=not a.no_render)
        elif a.command == "status": result = status(a.project)
        elif a.command == "stage": result = stage(a.project)
        elif a.command == "derive":
            from .derivation import derive
            result = derive(a.expression, variable=a.variable)
        elif a.command in {"review-subject", "attach-review"}:
            kind = "HUMAN_PROOF_REVIEW" if a.kind == "proof" else "HUMAN_REWRITE_REVIEW"
            unit = json.loads(a.unit.read_text(encoding="utf-8")) if a.unit else None
            if a.command == "review-subject":
                subject = scientific_review_subject(load_project_pack(a.pack), a.claim, kind, unit)
                result = {"subject": subject, "subject_sha256": fingerprint(subject), "decision": "NOT_EVALUATED", "default_review_id": "REVIEW-" + kind + "-" + a.claim}
            else: result = attach_review(a.pack, a.review, a.output, a.claim, kind, unit)
        else:
            from . import nature
            if a.command == "nature-status": result = nature.discovery()
            elif a.command == "nature-handoff": result = nature.prepare(a.project, a.capability)
            else: result = nature.receive(a.project, a.handoff, a.result, metadata=a.metadata)
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 0
    except (ValueError, OSError, KeyError, ImportError) as exc:
        print(json.dumps({"status": "BLOCKED", "detail": str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
