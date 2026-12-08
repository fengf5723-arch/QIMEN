"""Create a sealed, size-normalized, anonymized old/new figure review packet."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageOps


PAIRS = (
    ("PAIR-Q1", ("old/old_q1.png",), ("figures/RF-FIG-01-Q1-CERTIFICATES.png",)),
    ("PAIR-Q2", ("old/old_q2.png",), ("figures/RF-FIG-02-Q2-WILSON.png",)),
    ("PAIR-Q3", ("old/old_q3.png",), ("figures/RF-FIG-03-Q3-FIRST-PASSAGE.png",)),
    ("PAIR-Q4", ("old/old_q4_frontier.png", "old/old_q4_local.png"), ("figures/RF-FIG-04-Q4-BOUNDARY.png",)),
)

RUBRIC = (
    "core_answer_visibility",
    "evidence_traceability",
    "uncertainty_visibility",
    "claim_boundary_visibility",
    "paper_scale_legibility",
    "visual_economy",
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compose(paths: Iterable[Path], canvas_size: tuple[int, int] = (2200, 1350)) -> Image.Image:
    images = [Image.open(path).convert("RGB") for path in paths]
    if len(images) == 1:
        source = images[0]
    else:
        target_height = max(image.height for image in images)
        normalized = []
        for image in images:
            width = round(image.width * target_height / image.height)
            normalized.append(image.resize((width, target_height), Image.Resampling.LANCZOS))
        source = Image.new("RGB", (sum(image.width for image in normalized) + 30, target_height), "white")
        x = 0
        for image in normalized:
            source.paste(image, (x, 0))
            x += image.width + 30
    contained = ImageOps.contain(source, (canvas_size[0] - 80, canvas_size[1] - 80), Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", canvas_size, "white")
    canvas.paste(contained, ((canvas.width - contained.width) // 2, (canvas.height - contained.height) // 2))
    for image in images:
        image.close()
    return canvas


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--sealed-key", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20260821)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    packet = args.packet.resolve()
    sealed_key = args.sealed_key.resolve()
    if packet.exists() or sealed_key.exists():
        raise FileExistsError("refusing to overwrite blind-review packet or sealed key")
    packet.mkdir(parents=True)
    sealed_key.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(args.seed)
    public_pairs = []
    key_pairs = []
    for pair_id, old_paths, new_paths in PAIRS:
        order = ["old", "new"]
        rng.shuffle(order)
        candidates = {}
        identities = {}
        for label, identity in zip(("A", "B"), order):
            sources = old_paths if identity == "old" else new_paths
            output = packet / f"{pair_id}-candidate-{label}.png"
            composed = compose(workspace / source for source in sources)
            composed.save(output, format="PNG", optimize=True)
            candidates[label] = {"path": output.name, "sha256": sha256_file(output), "pixels": [2200, 1350]}
            identities[label] = {"identity": identity, "source_paths": list(sources)}
        public_pairs.append({"pair_id": pair_id, "candidates": candidates})
        key_pairs.append({"pair_id": pair_id, "identities": identities})

    packet_manifest = {
        "schema_version": 1,
        "review_type": "anonymized paired scientific-figure review",
        "instructions": [
            "Inspect both candidates visually; do not infer or search for their provenance.",
            "Score every rubric dimension from 1 (poor) to 5 (excellent).",
            "Choose A, B, or tie for each pair and justify the choice with observable evidence.",
            "Flag any factual overclaim, unreadable element, hidden uncertainty, or missing limitation.",
            "Return an overall winner only after completing all per-pair scores.",
        ],
        "rubric": list(RUBRIC),
        "pairs": public_pairs,
    }
    (packet / "packet.json").write_text(json.dumps(packet_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (packet / "REVIEW_INSTRUCTIONS.md").write_text(
        "# Anonymous scientific-figure review\n\n"
        "Use only `packet.json` and the eight candidate PNGs in this directory. Do not inspect parent directories, repository history, or filenames outside this packet. "
        "For each pair, score A and B on all six dimensions (1–5), choose `A`, `B`, or `tie`, and cite visible reasons. "
        "Write `independent-review.json` in this directory with per-pair scores, concerns, choice, and an overall recommendation.\n",
        encoding="utf-8",
    )
    sealed_key.write_text(
        json.dumps({"schema_version": 1, "seed": args.seed, "pairs": key_pairs}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"PACKET={packet}")
    print(f"SEALED_KEY={sealed_key}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
