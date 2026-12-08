"""Anonymize the frozen Q2 Python/MATLAB comparison for visual review."""

from __future__ import annotations

import argparse
import json
import random
import shutil
from pathlib import Path

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--comparison", type=Path, required=True)
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20260823)
    args = parser.parse_args()
    comparison = args.comparison.resolve()
    packet = args.packet.resolve()
    key = args.key.resolve()
    if packet.exists() or key.exists():
        raise FileExistsError("refusing to overwrite backend blind packet")
    packet.mkdir(parents=True)
    key.parent.mkdir(parents=True, exist_ok=True)
    identities = ["python", "matlab"]
    random.Random(args.seed).shuffle(identities)
    mapping = {}
    for label, identity in zip(("A", "B"), identities):
        shutil.copyfile(comparison / f"candidate-{identity}.png", packet / f"candidate-{label}.png")
        mapping[label] = identity
    (packet / "packet.json").write_text(json.dumps({
        "schema_version": 1,
        "task": "Blindly compare two renderings of the same four frozen Q2 estimates and Wilson intervals.",
        "restrictions": "Use only the two PNGs in this directory; do not infer or inspect provenance.",
        "rubric": ["academic_feel", "typography", "data_clarity", "paper_scale_legibility", "visual_economy"],
        "scoring": "1 poor to 5 excellent; choose A, B, or tie and cite only visible evidence.",
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    key.write_text(json.dumps({"schema_version": 1, "seed": args.seed, "mapping": mapping}, indent=2) + "\n", encoding="utf-8")
    print(f"PACKET={packet}")
    print(f"KEY={key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
