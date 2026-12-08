from __future__ import annotations

import argparse
import json
from pathlib import Path

from cumcm_lab.math_intuition import ReplayInput, prepare_clean_replay


def _input_spec(value: str) -> ReplayInput:
    try:
        category, relative_path = value.split(":", 1)
    except ValueError as error:
        raise argparse.ArgumentTypeError("use CATEGORY:RELATIVE_PATH") from error
    return ReplayInput(relative_path, category)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Create a filename-neutral allowlist workspace for a clean replay."
    )
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--allow", action="append", type=_input_spec, required=True)
    parser.add_argument("--forbidden-visible-token", action="append", default=[])
    parser.add_argument("--executor-isolation-confirmed", action="store_true")
    args = parser.parse_args()
    result = prepare_clean_replay(
        source_root=args.source_root,
        destination=args.destination,
        allowed_inputs=args.allow,
        executor_isolation_confirmed=args.executor_isolation_confirmed,
        forbidden_visible_tokens=args.forbidden_visible_token,
    )
    print(
        json.dumps(
            {
                "workspace": str(result.workspace),
                "manifest": str(result.manifest_path),
                "CONTAMINATION_STATUS": result.contamination_status,
                "REPLAY_VISIBLE_FILES": result.visible_files,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
