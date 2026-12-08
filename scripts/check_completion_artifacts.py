"""Check that a completion gate really covers the artifacts a skill requires.

The audit finding this closes: the delivery skill required
``delivery/ai-use/人工智能工具使用详情.md`` while neither its completion
conditions nor ``stage_frozen_delivery.py`` checked it, so a missing disclosure
artifact could not fail anything.

For every checked skill this script:

* parses the artifacts the ``references/refine-mode.md`` requires as output -- backticked path
  tokens on a line carrying a requirement verb, outside fenced code blocks;
* requires each of them to be registered in ``ARTIFACT_GATES`` together with the
  gate key that checks it and the implementation that produces that key;
* re-reads the implementation to prove the gate key is real, so a registry entry
  cannot claim coverage that no executable check provides;
* requires the skill's own completion section to state the artifact or the gate
  key for every entry marked ``documented``.

Skills outside ``CHECKED_SKILLS`` are reported as ``not_evaluated`` and never
count as passing.  A skipped check is never a satisfied check.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))

from _bootstrap import bootstrap_bundle  # noqa: E402


DELIVERY_STAGER = ".agents/skills/qimen-delivery/scripts/stage_frozen_delivery.py"
TYPESETTER_GATE = ".agents/skills/qimen-typesetter/scripts/checks/run_stage_gate.py"
PAPER_AUTHORITY = "src/cumcm_lab/paper_strategy/authority.py"
HANDOFF_CONTRACT = "src/cumcm_lab/contracts/handoff.py"

#: Skills whose completion gates this script evaluates.  Everything else is
#: reported separately and is explicitly not evaluated.
CHECKED_SKILLS: tuple[str, ...] = ("qimen-delivery", "qimen-typesetter")

#: A required output is a backticked path token on a line that also states a
#: requirement.  Fenced blocks are skipped: command examples are not artifacts.
REQUIREMENT_VERBS: tuple[str, ...] = (
    "必须",
    "须",
    "要求",
    "产出",
    "生成",
    "输出",
    "交付",
    "确认",
)
COMPLETION_HEADINGS: tuple[str, ...] = ("完成条件", "完成标准", "完成状态")
PATH_TOKEN = re.compile(r"`([^`\s]+\.(?:md|json|tex|pdf|yaml|yml|csv|txt|jsonl))`")
FENCE = re.compile(r"^\s*(?:```|~~~)")
HEADING = re.compile(r"^(#{1,6})\s*(.+?)\s*$")


@dataclass(frozen=True)
class ArtifactGate:
    """One required artifact, the gate key that checks it, and its evidence."""

    skill: str
    artifact: str
    requirement: str
    implementation: str
    gate_keys: tuple[str, ...]
    documented: bool
    note: str = ""


ARTIFACT_GATES: tuple[ArtifactGate, ...] = (
    ArtifactGate(
        skill="qimen-delivery",
        artifact="delivery/ai-use/人工智能工具使用详情.md",
        requirement="交付候选必须生成 `delivery/ai-use/人工智能工具使用详情.md`",
        implementation=DELIVERY_STAGER,
        gate_keys=("ai_use_detail_present", "AI_USE_DETAIL_NAME", "AI_USE_DETAIL_HEADING"),
        documented=True,
        note="AI-use disclosure detail; the artifact the audit found ungated.",
    ),
    ArtifactGate(
        skill="qimen-delivery",
        artifact="delivery/ai-use/ai-use-review.json",
        requirement="机器审阅记录 `delivery/ai-use/ai-use-review.json`",
        implementation=DELIVERY_STAGER,
        gate_keys=("ai_use_detail_present", "AI_USE_REVIEW_NAME"),
        documented=True,
        note="Machine review record that must exist beside the disclosure detail.",
    ),
    ArtifactGate(
        skill="qimen-delivery",
        artifact="delivery/handoff-manifest.json",
        requirement="`delivery/handoff-manifest.json`",
        implementation=PAPER_AUTHORITY,
        gate_keys=("delivery/handoff-manifest.json", "validate_delivery_candidate"),
        documented=True,
        note="Delivery's own staging manifest; frozen 1.0.1 path and fields.",
    ),
    ArtifactGate(
        skill="qimen-delivery",
        artifact="delivery/integrity-proof.json",
        requirement="`delivery/integrity-proof.json`",
        implementation=DELIVERY_STAGER,
        gate_keys=(
            "delivery_candidate_ready",
            "paper_strategy_approval_bound",
            "integrity-proof.json",
        ),
        documented=True,
        note="Staging integrity proof; every completion condition lives here.",
    ),
    ArtifactGate(
        skill="qimen-delivery",
        artifact="paper/candidates/<draft_id>/handoffs/<handoff_id>/handoff-manifest.json",
        requirement=(
            "`paper/candidates/<draft_id>/handoffs/<handoff_id>/handoff-manifest.json`"
        ),
        implementation=DELIVERY_STAGER,
        gate_keys=("verify_handoff", "producer_handoff"),
        documented=True,
        note="Upstream producer handoff consumed with purpose=delivery.",
    ),
    ArtifactGate(
        skill="qimen-delivery",
        artifact="results/final_results.json",
        requirement="`results/final_results.json`",
        implementation=DELIVERY_STAGER,
        gate_keys=("key_results_unchanged", "RESULTS_PROJECTION_PATH"),
        documented=True,
        note="Result projection re-derivable from the frozen result by pointer.",
    ),
    ArtifactGate(
        skill="qimen-delivery",
        artifact="QALL/result.md",
        requirement="`QALL/result.md`",
        implementation=DELIVERY_STAGER,
        gate_keys=("QALL", "result.md"),
        documented=False,
        note="Human-readable projection consumed by the typesetter result checks.",
    ),
    ArtifactGate(
        skill="qimen-delivery",
        artifact="论文/main.tex",
        requirement="`论文/main.tex`",
        implementation=PAPER_AUTHORITY,
        gate_keys=("论文/main.tex", "realized content changed"),
        documented=False,
        note="Realization output; bound by the authority hash check, not by the list.",
    ),
    ArtifactGate(
        skill="qimen-typesetter",
        artifact="论文/main.pdf",
        requirement="LaTeX/PDF",
        implementation=TYPESETTER_GATE,
        gate_keys=("main.{suffix}", "rendering_ready"),
        documented=False,
        note="Compiled output; required by the backend rendering report.",
    ),
    ArtifactGate(
        skill="qimen-typesetter",
        artifact="检查结果/cumcm_rendering.json",
        requirement="编译及页面 QA 证据",
        implementation=TYPESETTER_GATE,
        gate_keys=(
            "检查结果/cumcm_rendering.json",
            "rendering_ready",
            "rendering_report_sha256",
        ),
        documented=False,
        note="Rendering evidence, SHA-bound to the candidate state.",
    ),
)

#: Documents the contract both skills consume.  Checked only for existence so a
#: moved contract is reported instead of silently referenced.
CONTRACT_DOCUMENTS: tuple[tuple[str, str], ...] = (
    ("handoff contract", "docs/contracts/handoff-contract.md"),
    ("handoff contract implementation", HANDOFF_CONTRACT),
    ("handoff manifest schema", "schemas/handoff-manifest.schema.json"),
)


@dataclass
class Finding:
    skill: str
    artifact: str
    kind: str
    detail: str

    def as_dict(self) -> dict[str, str]:
        return {
            "skill": self.skill,
            "artifact": self.artifact,
            "kind": self.kind,
            "detail": self.detail,
        }


@dataclass
class SkillReport:
    skill: str
    declared_outputs: list[str] = field(default_factory=list)
    artifacts: list[dict] = field(default_factory=list)


def skill_body(root: Path, skill: str) -> str:
    """Return the formal-delivery requirements from the preserved refine reference."""

    path = root / ".agents" / "skills" / skill / "references" / "refine-mode.md"
    if not path.is_file():
        raise FileNotFoundError(f"missing skill: {path.relative_to(root).as_posix()}")
    lines = path.read_text(encoding="utf-8").splitlines()
    if lines and lines[0].strip() == "---":
        try:
            closing = lines.index("---", 1)
        except ValueError:
            closing = -1
        if closing > 0:
            lines = lines[closing + 1 :]
    return "\n".join(lines)


def unfenced_lines(body: str) -> list[str]:
    """Drop fenced code blocks so command examples are not read as artifacts."""

    kept: list[str] = []
    fenced = False
    for line in body.splitlines():
        if FENCE.match(line):
            fenced = not fenced
            continue
        if not fenced:
            kept.append(line)
    return kept


def declared_outputs(body: str) -> list[str]:
    """Artifacts the skill states it must produce, in first-appearance order."""

    found: list[str] = []
    for line in unfenced_lines(body):
        if not any(verb in line for verb in REQUIREMENT_VERBS):
            continue
        for token in PATH_TOKEN.findall(line):
            if token not in found:
                found.append(token)
    return found


def completion_section(body: str) -> str:
    """Text of the first heading that declares the skill's completion gate."""

    lines = body.splitlines()
    start: int | None = None
    for index, line in enumerate(lines):
        heading = HEADING.match(line)
        if heading and any(marker in heading.group(2) for marker in COMPLETION_HEADINGS):
            start = index
            break
    if start is None:
        return ""
    for index in range(start + 1, len(lines)):
        if HEADING.match(lines[index]):
            return "\n".join(lines[start:index])
    return "\n".join(lines[start:])


def implementation_text(root: Path, relative: str) -> str | None:
    path = root / relative
    if not path.is_file():
        return None
    return path.read_text(encoding="utf-8")


def check_artifact(
    root: Path,
    body: str,
    section: str,
    gate: ArtifactGate,
    findings: list[Finding],
) -> dict:
    result = {
        "skill": gate.skill,
        "artifact": gate.artifact,
        "implementation": gate.implementation,
        "gate_keys": list(gate.gate_keys),
        "documented": gate.documented,
        "note": gate.note,
        "declared": gate.requirement in body,
        "gate_implemented": False,
        "gate_documented": None,
        "missing_gate_keys": [],
    }
    if not result["declared"]:
        findings.append(
            Finding(
                gate.skill,
                gate.artifact,
                "NOT_DECLARED",
                "references/refine-mode.md no longer states this requirement: " + gate.requirement,
            )
        )
    text = implementation_text(root, gate.implementation)
    if text is None:
        result["missing_gate_keys"] = list(gate.gate_keys)
        findings.append(
            Finding(
                gate.skill,
                gate.artifact,
                "IMPLEMENTATION_MISSING",
                "gate implementation is absent: " + gate.implementation,
            )
        )
    else:
        missing = [key for key in gate.gate_keys if key not in text]
        result["missing_gate_keys"] = missing
        result["gate_implemented"] = not missing
        if missing:
            findings.append(
                Finding(
                    gate.skill,
                    gate.artifact,
                    "GATE_KEY_MISSING",
                    gate.implementation + " does not check: " + ", ".join(missing),
                )
            )
    if gate.documented:
        documented = gate.artifact in section or any(
            key in section for key in gate.gate_keys
        )
        result["gate_documented"] = documented
        if not documented:
            findings.append(
                Finding(
                    gate.skill,
                    gate.artifact,
                    "COMPLETION_CONDITION_MISSING",
                    "completion section does not state this artifact or its gate key",
                )
            )
    result["passed"] = (
        result["declared"]
        and result["gate_implemented"]
        and (result["gate_documented"] is not False)
    )
    return result


def check_skill(root: Path, skill: str, findings: list[Finding]) -> SkillReport:
    report = SkillReport(skill=skill)
    body = skill_body(root, skill)
    section = completion_section(body)
    report.declared_outputs = declared_outputs(body)
    registered = {gate.artifact for gate in ARTIFACT_GATES if gate.skill == skill}
    for token in report.declared_outputs:
        if token not in registered:
            findings.append(
                Finding(
                    skill,
                    token,
                    "UNGATED_REQUIRED_OUTPUT",
                    "references/refine-mode.md requires this output but no completion gate checks it",
                )
            )
    for gate in ARTIFACT_GATES:
        if gate.skill == skill:
            report.artifacts.append(
                check_artifact(root, body, section, gate, findings)
            )
    if not section:
        findings.append(
            Finding(
                skill,
                "<completion gate>",
                "COMPLETION_SECTION_MISSING",
                "references/refine-mode.md declares no 完成条件/完成标准 section",
            )
        )
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, help="Bundle root; defaults to the detected one")
    parser.add_argument("--output", type=Path, help="Write the JSON report here")
    parser.add_argument(
        "--skill",
        action="append",
        default=None,
        help="Restrict the evaluated skills (repeatable); default is CHECKED_SKILLS",
    )
    return parser.parse_args()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        # Artifact paths carry Chinese names; never fail the gate on console
        # encoding alone.
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = parse_args()
    root = (args.root.resolve() if args.root else bootstrap_bundle(Path(__file__)))
    skills = tuple(args.skill) if args.skill else CHECKED_SKILLS

    findings: list[Finding] = []
    reports: list[SkillReport] = []
    for skill in skills:
        try:
            reports.append(check_skill(root, skill, findings))
        except (OSError, ValueError) as exc:
            findings.append(Finding(skill, "<skill>", "SKILL_UNREADABLE", str(exc)))

    discovered = tuple(
        path.name
        for path in sorted((root / ".agents" / "skills").iterdir(), key=lambda item: item.name)
        if path.is_dir() and (path / "SKILL.md").is_file()
    )
    not_evaluated = [skill for skill in discovered if skill not in skills]

    documents = []
    for label, relative in CONTRACT_DOCUMENTS:
        present = (root / relative).is_file()
        documents.append({"label": label, "path": relative, "present": present})
        if not present:
            findings.append(
                Finding("<bundle>", relative, "CONTRACT_MISSING", label + " is absent")
            )

    report = {
        "schema_version": 1,
        "bundle_root": root.as_posix(),
        "checked_skills": list(skills),
        "not_evaluated_skills": not_evaluated,
        "not_evaluated_note": (
            "Skills outside checked_skills are not evaluated; they are neither "
            "passing nor failing here."
        ),
        "declared_outputs": {row.skill: row.declared_outputs for row in reports},
        "artifacts": [item for row in reports for item in row.artifacts],
        "contract_documents": documents,
        "findings": [item.as_dict() for item in findings],
        "passed": not findings,
    }
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    for row in report["artifacts"]:
        state = "OK" if row["passed"] else "FAIL"
        detail = "" if row["passed"] else " missing=" + ",".join(row["missing_gate_keys"])
        print(f"[{state}] {row['skill']}: {row['artifact']}{detail}")
    if findings:
        print(f"[FAIL] {len(findings)} completion-artifact problem(s):")
        for item in findings:
            print(f"  - {item.skill} | {item.artifact} | {item.kind}: {item.detail}")
        return 1
    print(
        "[OK] Completion artifacts are gated: "
        f"{len(report['artifacts'])} artifact(s) across {len(skills)} skill(s)."
    )
    print(
        "[OK] Not evaluated (never counted as passing): "
        + (", ".join(not_evaluated) if not_evaluated else "none")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
