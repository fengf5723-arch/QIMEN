"""Privacy-safe detached smoke for a portable bundle."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from cumcm_lab import __version__
from cumcm_lab.runtime.resources import RuntimeRoots, bundle_resource


CORE_SKILLS = (
    "qimen-router",
    "qimen-selection",
    "qimen-analysis",
    "qimen-insight",
    "qimen-modeling",
    "qimen-experiment",
    "qimen-figure",
    "qimen-review",
    "qimen-argument",
    "qimen-trust",
    "qimen-coach",
    "qimen-delivery",
    "qimen-typesetter",
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    args = parser.parse_args()
    roots = RuntimeRoots.resolve(
        project_root=args.project,
        workspace_root=args.workspace,
    )
    missing = [
        skill
        for skill in CORE_SKILLS
        if not bundle_resource(
            ".agents", "skills", skill, "SKILL.md", bundle_root=roots.bundle_root
        ).is_file()
    ]
    output = roots.project_root / "outputs" / "portable-smoke.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "fixture": "SYNTHETIC_LICENSE_SAFE",
        "status": "PASS" if not missing else "BLOCKED",
        "package_version": __version__,
        "core_skill_count": len(CORE_SKILLS) - len(missing),
        "missing_skills": missing,
        "bundle_root_name": roots.bundle_root.name,
        "project_root_is_separate": roots.project_root != roots.bundle_root,
        "workspace_root_is_separate": roots.workspace_root != roots.bundle_root,
        "router_basic_runtime": bundle_resource(
            ".agents", "skills", "qimen-router", "SKILL.md"
        ).is_file(),
    }
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": payload["status"], "output": str(output)}, ensure_ascii=False))
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
