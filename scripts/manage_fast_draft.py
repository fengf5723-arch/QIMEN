"""Explicit Fast Draft entrypoint; never installs, approves or advances state."""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path

try:
    from _bootstrap import bootstrap_bundle
except ModuleNotFoundError:  # imported as scripts.manage_fast_draft
    from scripts._bootstrap import bootstrap_bundle

bootstrap_bundle(__file__)

from jsonschema import ValidationError  # noqa: E402
from cumcm_lab.paper_strategy import fast_draft as fd  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["create", "plan-update", "apply-update", "check", "check-handoff", "verify-handoff", "performance", "event"])
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--draft", required=True)
    parser.add_argument("--revision", type=int, default=1)
    parser.add_argument("--input", type=Path, help="JSON request, plan or replacement specification")
    args = parser.parse_args()
    project = args.project.resolve()
    try:
        data = fd.read(args.input) if args.input else {}
        if args.action == "create":
            result = fd.create_draft(project, args.draft, data["request"], data["question_ids"])
        elif args.action == "plan-update":
            result = fd.plan_update(project, args.draft, args.revision, data.get("dependencies", {}), data.get("blocks"))
        elif args.action == "apply-update":
            result = fd.apply_update(project, args.draft, data["plan"], data["replacements"], data.get("resources"))
        elif args.action == "check":
            result = fd.validate_candidate(project, args.draft, args.revision)
        elif args.action == "check-handoff":
            result = fd.check_formal_handoff(project, args.draft, args.revision, data["review_ref"], data.get("approval_refs"))
        elif args.action == "verify-handoff":
            result = fd.verify_formal_handoff(project, data["manifest_path"], data["actual_inputs"], data["purpose"])
        elif args.action == "event":
            if data["event_type"] not in {"direction_writable", "last_critical_result_consumable", "approval_audit_complete"}:
                raise ValueError("EXTERNAL_EVENT_NOT_ALLOWED")
            result = fd.record_event(project, args.draft, **data)
        else:
            result = fd.performance_report(project, args.draft)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        # A passing candidate check with no declared evidence dependency must not be
        # read as evidence sufficiency; the exit code stays honest to "passed".
        if result.get("evidence_scope") == "NO_DEPENDENCIES_DECLARED":
            print("[NOTICE] evidence_scope=NO_DEPENDENCIES_DECLARED: no evidence dependency is declared, "
                  "so passed is not evidence sufficiency and not submission readiness.", file=sys.stderr)
        return 1 if result.get("passed") is False or result.get("ready_for_formal_handoff") is False else 0
    except ValidationError as exc:
        # A schema violation is a stable failure code, never a bare traceback.
        location = "/".join(str(part) for part in exc.absolute_path) or "<root>"
        print(json.dumps({"passed": False, "error": "SCHEMA_VALIDATION_FAILED",
                          "schema_location": location, "detail": exc.message}, ensure_ascii=False))
        return 1
    except (ValueError, OSError, KeyError) as exc:
        print(json.dumps({"passed": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
