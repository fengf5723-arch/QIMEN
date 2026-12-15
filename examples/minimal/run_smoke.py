"""Privacy-safe detached smoke for a portable bundle."""

from __future__ import annotations

import argparse
import json
import tempfile
from contextlib import ExitStack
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
    parser.add_argument("--project", type=Path, default=None)
    parser.add_argument("--workspace", type=Path, default=None)
    args = parser.parse_args()
    with ExitStack() as stack:
        tmp_dir: Path | None = None
        if args.project is None or args.workspace is None:
            tmp_dir = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="qimen_smoke_")))
        project_root = args.project if args.project is not None else (tmp_dir / "project")
        workspace_root = args.workspace if args.workspace is not None else (tmp_dir / "workspace")
        project_root.mkdir(parents=True, exist_ok=True)
        workspace_root.mkdir(parents=True, exist_ok=True)
        roots = RuntimeRoots.resolve(
            project_root=project_root,
            workspace_root=workspace_root,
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
