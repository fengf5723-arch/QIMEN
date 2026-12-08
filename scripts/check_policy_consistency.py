"""Check cross-Skill policy consistency against the unified policy registry.

Contract (see ``docs/contracts/policy-registry.md``):

1. ``references/policies/qimen-policies.yaml`` is the single authority for
   cross-Skill rules.  It must parse, declare every required policy with all
   required fields and unique ids, and every reference it makes (scope skills,
   binding sites) must resolve to a real file inside the bundle.
2. Scanned documents are ``.agents/skills/**/SKILL.md``, every
   ``.agents/skills/**/references/**/*.md`` and every ``references/**/*.md``.
   The registry itself and everything under ``references/policies/`` are never
   scanned, so the single authority can never be reported as a conflict source.
3. For each governed topic the scanner classifies clauses as an allowing or a
   forbidding stance, anchored on the topic's own vocabulary.  Two opposite
   stances on one topic are a conflict unless both sides are *scoped*: the list
   item / paragraph they live in cites the registry path and a policy id.
4. A governed stance that is not scoped is reported as ``SELF_DEFINED_RULE``
   with file, line and the original text, because the Skill is defining a
   cross-Skill rule instead of deferring to the registry.
5. Every policy may declare binding sites: documents that must cite that policy.
   A missing citation is reported as ``UNBOUND_POLICY_SITE``.
6. What the scanner cannot classify is reported as ``UNKNOWN_*`` and fails the
   run instead of silently passing.

Deliberate detection boundaries:

* ``SELF_DEFINED_RULE`` applies to Skill documents (``.agents/skills/**``),
  because the registry addresses Skills.  Root ``references/**`` knowledge
  documents are still scanned for mutual contradictions.
* A "provider" is an external capability supplier (``provider``, ``提供者``,
  ``外部能力``, ``外部模型服务``); a bare reference to an external *skill
  directory* is a dependency path, not a provider, and is not treated as a
  provider-authority stance.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _bootstrap import bootstrap_bundle  # noqa: E402

DEFAULT_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_RELATIVE = "references/policies/qimen-policies.yaml"
REGISTRY_DIRECTORY = "references/policies"
SKILLS_DIRECTORY = ".agents/skills"
REFERENCES_DIRECTORY = "references"

REQUIRED_POLICY_IDS = (
    "external-style-skills",
    "provider-authority",
    "external-write-scope",
    "evidence-authority",
)
REQUIRED_REGISTRY_FIELDS = (
    "version",
    "registry_id",
    "authority",
    "statement",
    "policies",
    "binding",
)
REQUIRED_POLICY_FIELDS = (
    "id",
    "statement",
    "scope",
    "authority",
    "rationale",
    "applies_when",
    "does_not_apply_when",
)
POLICY_ID_PATTERN = re.compile(r"^[a-z][a-z0-9-]{2,63}$")
#: Scope entries that name an actor class instead of an installed Skill.
NON_SKILL_SCOPE_ALIASES = frozenset({"external-providers"})

CLAUSE_SPLIT = re.compile(r"[。；;！!？?\n]")
SUB_CLAUSE_SPLIT = re.compile(r"[，,]")
LIST_ITEM = re.compile(r"^(?P<indent>[ ]*)(?:[-*+]|\d+[.)])[ ]+")


class RegistryError(ValueError):
    """Raised when the registry file cannot be read as the supported subset."""


# --------------------------------------------------------------------------- #
# Restricted YAML subset loader (no PyYAML dependency).
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Token:
    lineno: int
    indent: int
    text: str


def _tokenize(text: str) -> list[_Token]:
    tokens: list[_Token] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        leading = raw[: len(raw) - len(raw.lstrip())]
        if "\t" in leading:
            raise RegistryError(f"line {number}: tab indentation is not supported")
        tokens.append(_Token(number, len(leading), stripped))
    return tokens


def _parse_scalar(raw: str, lineno: int) -> Any:
    value = raw.strip()
    if not value:
        return None
    if value.startswith("["):
        if not value.endswith("]"):
            raise RegistryError(f"line {lineno}: unterminated flow sequence")
        body = value[1:-1].strip()
        if not body:
            return []
        return [_parse_scalar(part, lineno) for part in _split_flow(body, lineno)]
    if value[0] in {"'", '"'}:
        quote = value[0]
        if len(value) < 2 or not value.endswith(quote):
            raise RegistryError(f"line {lineno}: unterminated quoted scalar")
        inner = value[1:-1]
        if quote == "'":
            return inner.replace("''", "'")
        return (
            inner.replace('\\"', '"')
            .replace("\\n", "\n")
            .replace("\\t", "\t")
            .replace("\\\\", "\\")
        )
    if value in {"null", "~"}:
        return None
    if value in {"true", "false"}:
        return value == "true"
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    return value


def _split_flow(body: str, lineno: int) -> list[str]:
    parts: list[str] = []
    current = ""
    quote: str | None = None
    depth = 0
    for char in body:
        if quote:
            current += char
            if char == quote:
                quote = None
            continue
        if char in {"'", '"'}:
            quote = char
            current += char
            continue
        if char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth < 0:
                raise RegistryError(f"line {lineno}: unbalanced flow sequence")
        if char == "," and depth == 0:
            parts.append(current)
            current = ""
            continue
        current += char
    if quote:
        raise RegistryError(f"line {lineno}: unterminated quote inside flow sequence")
    parts.append(current)
    return [part.strip() for part in parts if part.strip()]


def _is_inline_mapping(text: str) -> bool:
    match = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:(?:\s|$)", text)
    return match is not None


def _parse_mapping(
    tokens: list[_Token], position: int, indent: int
) -> tuple[dict[str, Any], int]:
    result: dict[str, Any] = {}
    while position < len(tokens):
        token = tokens[position]
        if token.indent < indent:
            break
        if token.indent > indent:
            raise RegistryError(f"line {token.lineno}: unexpected indentation")
        if LIST_ITEM.match(token.text):
            break
        if ":" not in token.text:
            raise RegistryError(f"line {token.lineno}: expected 'key: value'")
        key, _, raw_value = token.text.partition(":")
        key = key.strip()
        if not key:
            raise RegistryError(f"line {token.lineno}: empty mapping key")
        if key in result:
            raise RegistryError(f"line {token.lineno}: duplicate key {key!r}")
        raw_value = raw_value.strip()
        position += 1
        if raw_value:
            result[key] = _parse_scalar(raw_value, token.lineno)
            continue
        if position < len(tokens) and (
            tokens[position].indent > indent
            or (tokens[position].indent == indent and LIST_ITEM.match(tokens[position].text))
        ):
            nested_indent = tokens[position].indent
            value, position = _parse_node(tokens, position, nested_indent)
            result[key] = value
        else:
            result[key] = None
    return result, position


def _parse_sequence(
    tokens: list[_Token], position: int, indent: int
) -> tuple[list[Any], int]:
    items: list[Any] = []
    while position < len(tokens):
        token = tokens[position]
        if token.indent != indent or not LIST_ITEM.match(token.text):
            break
        body = LIST_ITEM.sub("", token.text, count=1).strip()
        if not body:
            position += 1
            if position < len(tokens) and tokens[position].indent > indent:
                value, position = _parse_node(tokens, position, tokens[position].indent)
            else:
                value = None
            items.append(value)
            continue
        if _is_inline_mapping(body):
            inner_indent = indent + 2
            tokens[position] = _Token(token.lineno, inner_indent, body)
            value, position = _parse_mapping(tokens, position, inner_indent)
            items.append(value)
            continue
        position += 1
        items.append(_parse_scalar(body, token.lineno))
    return items, position


def _parse_node(tokens: list[_Token], position: int, indent: int) -> tuple[Any, int]:
    if position >= len(tokens):
        return None, position
    if LIST_ITEM.match(tokens[position].text):
        return _parse_sequence(tokens, position, indent)
    return _parse_mapping(tokens, position, indent)


def parse_registry_text(text: str) -> dict[str, Any]:
    """Parse the restricted YAML subset used by the registry file."""

    tokens = _tokenize(text)
    if not tokens:
        raise RegistryError("registry file is empty")
    value, position = _parse_node(tokens, 0, tokens[0].indent)
    if position != len(tokens):
        raise RegistryError(f"line {tokens[position].lineno}: trailing content")
    if not isinstance(value, dict):
        raise RegistryError("registry root must be a mapping")
    return value


def load_registry(root: Path) -> dict[str, Any]:
    """Read and parse the registry of ``root``."""

    path = root / REGISTRY_RELATIVE
    if not path.is_file():
        raise RegistryError(f"MISSING_REGISTRY: {REGISTRY_RELATIVE}")
    return parse_registry_text(path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# Findings.
# --------------------------------------------------------------------------- #


@dataclass
class Finding:
    """One machine-readable check result."""

    code: str
    severity: str
    detail: str
    file: str | None = None
    line: int | None = None
    text: str | None = None
    policy: str | None = None

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "code": self.code,
            "severity": self.severity,
            "detail": self.detail,
        }
        if self.file is not None:
            payload["file"] = self.file
        if self.line is not None:
            payload["line"] = self.line
        if self.text is not None:
            payload["text"] = self.text
        if self.policy is not None:
            payload["policy"] = self.policy
        return payload

    def render(self) -> str:
        location = self.file or "<registry>"
        if self.line is not None:
            location = f"{location}:{self.line}"
        rendered = f"{self.code} [{self.severity}] {location} {self.detail}"
        if self.text:
            rendered += f" | {self.text}"
        return rendered


# --------------------------------------------------------------------------- #
# Registry validation.
# --------------------------------------------------------------------------- #


def _require_string_list(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(
        isinstance(item, str) and item.strip() for item in value
    )


def validate_registry(root: Path, registry: dict[str, Any]) -> tuple[list[Finding], dict[str, dict]]:
    """Validate the registry itself: fields, unique ids and resolvable references."""

    findings: list[Finding] = []
    for name in REQUIRED_REGISTRY_FIELDS:
        if not registry.get(name):
            findings.append(
                Finding("REGISTRY_FIELD_MISSING", "fail", f"registry field {name!r} is missing or empty")
            )
    binding = registry.get("binding")
    if isinstance(binding, dict):
        declared = binding.get("registry_path")
        if declared != REGISTRY_RELATIVE:
            findings.append(
                Finding(
                    "REGISTRY_PATH_MISMATCH",
                    "fail",
                    f"binding.registry_path must be {REGISTRY_RELATIVE!r}, found {declared!r}",
                )
            )
    else:
        findings.append(Finding("REGISTRY_FIELD_MISSING", "fail", "binding must be a mapping"))

    policies = registry.get("policies")
    if not isinstance(policies, list) or not policies:
        findings.append(Finding("REGISTRY_POLICIES_INVALID", "fail", "policies must be a non-empty sequence"))
        return findings, {}

    known: dict[str, dict] = {}
    for entry in policies:
        if not isinstance(entry, dict):
            findings.append(Finding("REGISTRY_POLICY_INVALID", "fail", "policy entries must be mappings"))
            continue
        policy_id = entry.get("id")
        if not isinstance(policy_id, str) or not POLICY_ID_PATTERN.match(policy_id):
            findings.append(
                Finding("REGISTRY_POLICY_ID_INVALID", "fail", f"invalid policy id {policy_id!r}")
            )
            continue
        if policy_id in known:
            findings.append(
                Finding("REGISTRY_POLICY_ID_DUPLICATE", "fail", f"policy id {policy_id!r} is declared twice", policy=policy_id)
            )
            continue
        known[policy_id] = entry
        for name in REQUIRED_POLICY_FIELDS:
            if name not in entry or entry[name] in ("", None, [], {}):
                findings.append(
                    Finding(
                        "REGISTRY_POLICY_FIELD_MISSING",
                        "fail",
                        f"policy {policy_id!r} is missing required field {name!r}",
                        policy=policy_id,
                    )
                )
        for name in ("statement", "authority", "rationale"):
            if name in entry and not isinstance(entry[name], str):
                findings.append(
                    Finding(
                        "REGISTRY_POLICY_FIELD_TYPE",
                        "fail",
                        f"policy {policy_id!r} field {name!r} must be a string",
                        policy=policy_id,
                    )
                )
        for name in ("applies_when", "does_not_apply_when"):
            if name in entry and not _require_string_list(entry[name]):
                findings.append(
                    Finding(
                        "REGISTRY_POLICY_FIELD_TYPE",
                        "fail",
                        f"policy {policy_id!r} field {name!r} must be a non-empty string list",
                        policy=policy_id,
                    )
                )
        scope = entry.get("scope")
        if not isinstance(scope, dict):
            findings.append(
                Finding("REGISTRY_SCOPE_INVALID", "fail", f"policy {policy_id!r} scope must be a mapping", policy=policy_id)
            )
            continue
        skills = scope.get("skills")
        if not _require_string_list(skills):
            findings.append(
                Finding(
                    "REGISTRY_SCOPE_INVALID",
                    "fail",
                    f"policy {policy_id!r} scope.skills must be a non-empty string list",
                    policy=policy_id,
                )
            )
        else:
            for skill in skills:
                if skill in NON_SKILL_SCOPE_ALIASES:
                    continue
                target = root / SKILLS_DIRECTORY / str(skill) / "SKILL.md"
                if not target.is_file():
                    findings.append(
                        Finding(
                            "REGISTRY_SCOPE_REFERENCE_MISSING",
                            "fail",
                            f"policy {policy_id!r} scope.skills references missing skill {skill!r}",
                            file=target.relative_to(root).as_posix(),
                            policy=policy_id,
                        )
                    )
        stages = scope.get("stages")
        if not _require_string_list(stages):
            findings.append(
                Finding(
                    "REGISTRY_SCOPE_INVALID",
                    "fail",
                    f"policy {policy_id!r} scope.stages must be a non-empty string list",
                    policy=policy_id,
                )
            )
        can_write = scope.get("can_write_main_text")
        advice_only = scope.get("advice_or_findings_only")
        if can_write is not None or advice_only is not None:
            if not _require_string_list(can_write) or not _require_string_list(advice_only):
                findings.append(
                    Finding(
                        "REGISTRY_SCOPE_INVALID",
                        "fail",
                        f"policy {policy_id!r} must declare both can_write_main_text and "
                        "advice_or_findings_only as non-empty string lists",
                        policy=policy_id,
                    )
                )
            else:
                overlap = sorted(set(can_write) & set(advice_only))
                if overlap:
                    findings.append(
                        Finding(
                            "REGISTRY_SCOPE_OVERLAP",
                            "fail",
                            f"policy {policy_id!r} lists {overlap} as both writers and advisors",
                            policy=policy_id,
                        )
                    )
                for name in [*can_write, *advice_only]:
                    if name in NON_SKILL_SCOPE_ALIASES:
                        continue
                    target = root / SKILLS_DIRECTORY / str(name) / "SKILL.md"
                    if not target.is_file():
                        findings.append(
                            Finding(
                                "REGISTRY_SCOPE_REFERENCE_MISSING",
                                "fail",
                                f"policy {policy_id!r} write-scope references missing skill {name!r}",
                                file=target.relative_to(root).as_posix(),
                                policy=policy_id,
                            )
                        )

    for policy_id in REQUIRED_POLICY_IDS:
        if policy_id not in known:
            findings.append(
                Finding(
                    "REGISTRY_POLICY_MISSING",
                    "fail",
                    f"required policy {policy_id!r} is not declared",
                    policy=policy_id,
                )
            )
    return findings, known


def validate_binding_sites(
    root: Path, registry: dict[str, Any], known: dict[str, dict]
) -> tuple[list[Finding], list[str]]:
    """Validate declared binding sites and return informational notes."""

    findings: list[Finding] = []
    notes: list[str] = []
    binding = registry.get("binding")
    sites = binding.get("required_citation_sites") if isinstance(binding, dict) else None
    if not isinstance(sites, list) or not sites:
        findings.append(
            Finding("REGISTRY_BINDING_MISSING", "fail", "binding.required_citation_sites must be a non-empty sequence")
        )
        return findings, notes
    for site in sites:
        if not isinstance(site, dict):
            findings.append(Finding("REGISTRY_BINDING_INVALID", "fail", "binding sites must be mappings"))
            continue
        relative = site.get("path")
        policies = site.get("policies")
        if not isinstance(relative, str) or not relative:
            findings.append(Finding("REGISTRY_BINDING_INVALID", "fail", "binding site needs a 'path'"))
            continue
        if not _require_string_list(policies):
            findings.append(
                Finding("REGISTRY_BINDING_INVALID", "fail", f"binding site {relative!r} needs a non-empty 'policies' list")
            )
            continue
        target = root / relative
        if not target.is_file():
            findings.append(
                Finding("REGISTRY_BINDING_REFERENCE_MISSING", "fail", f"binding site {relative!r} does not exist", file=relative)
            )
            continue
        text = target.read_text(encoding="utf-8")
        if REGISTRY_RELATIVE not in text:
            findings.append(
                Finding(
                    "UNBOUND_POLICY_SITE",
                    "fail",
                    f"binding site does not cite {REGISTRY_RELATIVE}",
                    file=relative,
                    policy=",".join(policies),
                )
            )
        for policy_id in policies:
            if policy_id not in known:
                findings.append(
                    Finding(
                        "REGISTRY_BINDING_UNKNOWN_POLICY",
                        "fail",
                        f"binding site {relative!r} cites undeclared policy {policy_id!r}",
                        file=relative,
                        policy=policy_id,
                    )
                )
                continue
            if policy_id not in text:
                findings.append(
                    Finding(
                        "UNBOUND_POLICY_SITE",
                        "fail",
                        f"binding site does not cite policy {policy_id!r}",
                        file=relative,
                        policy=policy_id,
                    )
                )
    for policy_id in known:
        if not any(
            isinstance(site, dict) and policy_id in (site.get("policies") or []) for site in sites
        ):
            notes.append(
                f"policy {policy_id} declares no binding site: no document is required to cite it yet"
            )
    return findings, notes


# --------------------------------------------------------------------------- #
# Document scanning.
# --------------------------------------------------------------------------- #


@dataclass
class TopicRule:
    """Vocabulary and stance patterns for one governed topic."""

    policy_id: str
    label: str
    keywords: tuple[re.Pattern[str], ...]
    allow: tuple[re.Pattern[str], ...]
    deny: tuple[re.Pattern[str], ...]
    unknown: re.Pattern[str]
    allow_label: str
    deny_label: str
    require_all: tuple[re.Pattern[str], ...] = ()


def _compile(*patterns: str) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern) for pattern in patterns)


STYLE_SKILL = r"(?:humanizer(?:-zh)?|paper-spine)"
PROVIDER = r"(?:provider|提供者|外部能力|外部提供者|外部模型服务|外部技能|nature\s*skills?|nature-skill)"
GATE_OBJECT = r"(?:门禁|状态机|项目状态|状态推进|state|trust|review|delivery|评审|审查|交付凭证|submission-ready|验收)"
FACT_SOURCE = r"(?:Results Manifest|results-manifest|结果清单|Claim Ledger|Verified Claim|已登记实验|冻结证据|final_results\.json)"
WRITE_ACTION = r"(?:改写|修改|覆盖|重写|写入|回填|改动|更新|代写|润色)"
PAPER_OBJECT = r"(?:正文|论文|稿件|author\s*稿|refined\s*稿|正式内容|候选稿|三层稿|main text)"
WRITE_MODAL = r"(?:可以|可|允许|不得|禁止|不能|无权|只能|唯一|有权|负责|必须|无需)"

TOPIC_RULES: tuple[TopicRule, ...] = (
    TopicRule(
        policy_id="external-style-skills",
        label="外部 humanizer / paper-spine 类技能的使用边界",
        keywords=_compile(STYLE_SKILL),
        allow=_compile(
            rf"(?:可|可以|允许|应当|应|必须|需要|建议|支持|授权)[^，,。；;！!？?]{{0,24}}"
            rf"(?:调用|触发|使用|依赖|导入|引入|借助|接入|启用)"
        ),
        deny=_compile(
            rf"(?:不得|禁止|不允许|严禁|无需|不需要|不额外|不要)[^，,。；;！!？?]{{0,24}}"
            rf"(?:触发|调用|使用|依赖|导入|引入|借助|接入|新增|顶替|生成)"
        ),
        unknown=re.compile(r"(?:允许|权限|授权|authority|禁止|不得|只能|唯一|必须|应当)"),
        allow_label="允许使用外部风格技能",
        deny_label="禁止依赖外部风格技能",
    ),
    TopicRule(
        policy_id="external-write-scope",
        label="正文改写权限（谁能改写正文、谁只能给建议或 findings）",
        keywords=_compile(
            PROVIDER,
            STYLE_SKILL,
            r"qimen-(?:argument|typesetter|trust|review|figure|delivery)",
        ),
        allow=_compile(
            rf"(?:可以|可|允许|有权|负责)[^，,。；;！!？?]{{0,20}}{WRITE_ACTION}"
            rf"|(?:唯一|只有|只能)[^，,。；;！!？?]{{0,6}}{WRITE_ACTION}"
        ),
        deny=_compile(
            rf"(?:不得|禁止|不允许|不能|无权|不可)[^，,。；;！!？?]{{0,20}}{WRITE_ACTION}"
        ),
        unknown=re.compile(WRITE_MODAL),
        allow_label="允许改写论文正文",
        deny_label="禁止改写论文正文",
        require_all=(re.compile(WRITE_ACTION), re.compile(PAPER_OBJECT)),
    ),
    TopicRule(
        policy_id="provider-authority",
        label="外部能力提供者不得绕过 QIMEN state/trust/review/delivery 门禁",
        keywords=_compile(PROVIDER),
        allow=_compile(
            r"(?:可以|可|允许|无需|不必|直接)[^，,。；;！!？?]{0,16}(?:绕过|跳过|不经|不经过|替代|覆盖)"
        ),
        deny=_compile(
            r"(?:不得|禁止|不允许|不能|严禁|必须)[^，,。；;！!？?]{0,16}(?:绕过|跳过|不经|不经过|替代)"
        ),
        unknown=re.compile(r"(?:允许|权限|授权|authority|不得|禁止|只能|唯一|必须|可以|可)"),
        allow_label="允许绕过 QIMEN 门禁",
        deny_label="禁止绕过 QIMEN 门禁",
        require_all=(re.compile(GATE_OBJECT),),
    ),
    TopicRule(
        policy_id="evidence-authority",
        label="科学事实唯一权威：已登记实验 + Results Manifest + Verified Claim Ledger",
        keywords=_compile(FACT_SOURCE),
        allow=_compile(
            r"(?:唯一|单一)[^，,。；;！!？?]{0,8}(?:权威|事实源|事实来源|科学事实)"
            r"|(?:唯一|单一)[^，,。；;！!？?]{0,6}(?:事实|证据)[^，,。；;！!？?]{0,6}(?:来源|权威|源)"
            r"|(?:只能|必须)[^，,。；;！!？?]{0,12}(?:来自|引用)[^，,。；;！!？?]{0,20}"
            r"(?:已登记|登记|冻结|结果清单|Results Manifest|Claim Ledger|源实验)"
        ),
        deny=_compile(
            r"(?:作者|模型|外部技能|provider|提供者|记忆|常识|直觉)[^，,。；;！!？?]{0,10}"
            r"(?:即|就是|作为|成为|就是唯一)[^，,。；;！!？?]{0,6}(?:权威|事实源|唯一来源)"
            r"|(?:唯一|单一)[^，,。；;！!？?]{0,3}(?:权威|事实源|事实来源)"
        ),
        unknown=re.compile(r"(?:唯一|单一)[^，,。；;！!？?]{0,8}(?:权威|来源|事实|证据)"),
        allow_label="事实只能来自登记证据链",
        deny_label="登记证据链之外另有事实权威",
    ),
)


@dataclass
class Document:
    """One scanned markdown document."""

    relative: str
    is_skill: bool
    lines: list[str] = field(default_factory=list)


def scan_documents(root: Path) -> list[Document]:
    """Return every policy-scanned document, never including the registry."""

    documents: list[Document] = []
    seen: set[Path] = set()
    candidates: list[tuple[Path, bool]] = []
    skills_root = root / SKILLS_DIRECTORY
    if skills_root.is_dir():
        candidates.extend((path, True) for path in skills_root.rglob("SKILL.md"))
        for path in skills_root.rglob("*.md"):
            if path.name != "SKILL.md" and "references" in path.parts:
                candidates.append((path, True))
    references_root = root / REFERENCES_DIRECTORY
    if references_root.is_dir():
        candidates.extend((path, False) for path in references_root.rglob("*.md"))
    for path, is_skill in sorted(candidates, key=lambda item: item[0].as_posix()):
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        relative = path.relative_to(root).as_posix()
        if relative.startswith(REGISTRY_DIRECTORY + "/"):
            continue
        documents.append(
            Document(relative=relative, is_skill=is_skill, lines=path.read_text(encoding="utf-8").splitlines())
        )
    return documents


def item_window(lines: list[str], index: int) -> list[str]:
    """Return the list item or paragraph the line at ``index`` belongs to."""

    start = index
    while start > 0:
        previous = lines[start - 1]
        if not previous.strip() or LIST_ITEM.match(previous):
            break
        start -= 1
    end = index
    while end + 1 < len(lines):
        following = lines[end + 1]
        if not following.strip() or LIST_ITEM.match(following):
            break
        end += 1
    return lines[start : end + 1]


def clauses(line: str) -> list[str]:
    """Split a line into clauses on sentence punctuation and commas."""

    pieces: list[str] = []
    for sentence in CLAUSE_SPLIT.split(line):
        pieces.extend(part.strip() for part in SUB_CLAUSE_SPLIT.split(sentence))
    return [piece for piece in pieces if piece]


def _matches_any(patterns: Sequence[re.Pattern[str]], text: str) -> bool:
    return any(pattern.search(text) for pattern in patterns)


def scan_topics(root: Path, documents: Sequence[Document], policies: dict[str, dict]) -> tuple[list[Finding], list[dict]]:
    """Detect contradictory or self-defined cross-Skill rules per topic."""

    findings: list[Finding] = []
    summaries: list[dict] = []
    for rule in TOPIC_RULES:
        if rule.policy_id not in policies:
            summaries.append({"policy": rule.policy_id, "status": "registry_missing", "evidence": 0})
            continue
        policy = policies[rule.policy_id]
        # (finding, registry-scoped?, comes from a Skill document)
        evidence: list[tuple[Finding, bool, bool]] = []
        unknown_evidence: list[Finding] = []
        for document in documents:
            for index, line in enumerate(document.lines, start=1):
                if not _matches_any(rule.keywords, line):
                    continue
                window_text = "\n".join(item_window(document.lines, index - 1))
                scoped = REGISTRY_RELATIVE in window_text and any(
                    policy_id in window_text for policy_id in policies
                )
                for clause in clauses(line):
                    if not _matches_any(rule.keywords, clause):
                        continue
                    if rule.require_all and not all(
                        pattern.search(clause) for pattern in rule.require_all
                    ):
                        continue
                    text = clause.strip()
                    if _matches_any(rule.deny, clause):
                        evidence.append(
                            (
                                Finding(
                                    "TOPIC_STANCE_DENY",
                                    "note",
                                    rule.deny_label,
                                    document.relative,
                                    index,
                                    text,
                                    rule.policy_id,
                                ),
                                scoped,
                                document.is_skill,
                            )
                        )
                    elif _matches_any(rule.allow, clause):
                        evidence.append(
                            (
                                Finding(
                                    "TOPIC_STANCE_ALLOW",
                                    "note",
                                    rule.allow_label,
                                    document.relative,
                                    index,
                                    text,
                                    rule.policy_id,
                                ),
                                scoped,
                                document.is_skill,
                            )
                        )
                    elif rule.unknown.search(clause):
                        unknown_evidence.append(
                            Finding(
                                "UNKNOWN_TOPIC_STANCE",
                                "unknown",
                                f"cannot classify the {rule.policy_id} stance of this clause",
                                document.relative,
                                index,
                                text,
                                rule.policy_id,
                            )
                        )
        allow_evidence = [item for item, _, _ in evidence if item.code == "TOPIC_STANCE_ALLOW"]
        deny_evidence = [item for item, _, _ in evidence if item.code == "TOPIC_STANCE_DENY"]
        unscoped_skill = [
            item for item, scoped, is_skill in evidence if not scoped and is_skill
        ]
        unscoped_reference = [
            item for item, scoped, is_skill in evidence if not scoped and not is_skill
        ]
        for item in unscoped_skill:
            findings.append(
                Finding(
                    "SELF_DEFINED_RULE",
                    "fail",
                    f"Skill defines a {rule.policy_id} rule without citing {REGISTRY_RELATIVE}",
                    item.file,
                    item.line,
                    item.text,
                    rule.policy_id,
                )
            )
        status = "ok"
        if allow_evidence and deny_evidence:
            unscoped = [*unscoped_skill, *unscoped_reference]
            if unscoped:
                findings.append(
                    Finding(
                        "TOPIC_CONTRADICTION",
                        "fail",
                        f"opposite {rule.policy_id} rules coexist without registry scope: "
                        + "; ".join(f"{item.file}:{item.line} {item.text}" for item in unscoped[:4]),
                        unscoped[0].file,
                        unscoped[0].line,
                        unscoped[0].text,
                        rule.policy_id,
                    )
                )
                status = "conflict"
        elif not allow_evidence and not deny_evidence:
            status = "no_evidence"
        findings.extend(unknown_evidence)
        findings.extend(allow_evidence)
        findings.extend(deny_evidence)
        summaries.append(
            {
                "policy": rule.policy_id,
                "label": rule.label,
                "status": status,
                "allow_evidence": len(allow_evidence),
                "deny_evidence": len(deny_evidence),
                "unknown_evidence": len(unknown_evidence),
                "scoped": not unscoped_skill,
                "unscoped_reference_evidence": len(unscoped_reference),
                "registry_statement": str(policy.get("statement", ""))[:120],
            }
        )
    return findings, summaries


# --------------------------------------------------------------------------- #
# Entry points.
# --------------------------------------------------------------------------- #


def run(root: Path) -> dict[str, Any]:
    """Run every policy-consistency check for ``root``."""

    root = Path(root).resolve()
    findings: list[Finding] = []
    notes: list[str] = []
    try:
        registry = load_registry(root)
    except (OSError, RegistryError) as exc:
        findings.append(Finding("REGISTRY_UNREADABLE", "fail", str(exc)))
        return {
            "check": "policy_consistency",
            "root": root.as_posix(),
            "registry": REGISTRY_RELATIVE,
            "documents_scanned": 0,
            "policies": [],
            "topics": [],
            "findings": [item.as_dict() for item in findings],
            "notes": notes,
            "unknown_count": 0,
            "passed": False,
        }
    registry_findings, policies = validate_registry(root, registry)
    findings.extend(registry_findings)
    binding_findings, binding_notes = validate_binding_sites(root, registry, policies)
    findings.extend(binding_findings)
    notes.extend(binding_notes)
    documents = scan_documents(root)
    if documents and REGISTRY_RELATIVE in {document.relative for document in documents}:
        findings.append(
            Finding(
                "REGISTRY_SCANNED_AS_DOCUMENT",
                "fail",
                "the unified policy registry must never be scanned as a conflict source",
                REGISTRY_RELATIVE,
            )
        )
    topic_findings, topics = scan_topics(root, documents, policies)
    findings.extend(topic_findings)
    failures = [item for item in findings if item.severity in {"fail", "unknown"}]
    unknown_count = len([item for item in findings if item.severity == "unknown"])
    return {
        "check": "policy_consistency",
        "root": root.as_posix(),
        "registry": REGISTRY_RELATIVE,
        "documents_scanned": len(documents),
        "skill_documents_scanned": len([item for item in documents if item.is_skill]),
        "policies": sorted(policies),
        "topics": topics,
        "findings": [item.as_dict() for item in findings],
        "notes": notes,
        "finding_count": len(findings),
        "failure_count": len(failures),
        "unknown_count": unknown_count,
        "passed": not failures,
    }


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=None, help="bundle root; defaults to the resolved bundle")
    parser.add_argument("--output", type=Path, default=None, help="write the full JSON report here")
    parser.add_argument("--quiet", action="store_true", help="only print the summary line")
    return parser.parse_args(argv)


def _configure_stdout() -> None:
    """Keep Chinese evidence text printable on non-UTF-8 consoles.

    The full text always lands in the JSON report; the console writer must never
    crash on a legacy code page, so unencodable characters are escaped instead.
    """

    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is None:
        return
    try:
        reconfigure(encoding="utf-8", errors="backslashreplace")
    except (ValueError, OSError):  # pragma: no cover - stream dependent
        return


def main(argv: Sequence[str] | None = None) -> int:
    """Run the checker and return a process exit code."""

    args = parse_args(argv)
    root = args.root.resolve() if args.root is not None else Path(bootstrap_bundle(__file__)).resolve()
    report = run(root)
    _configure_stdout()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    for item in report["findings"]:
        if item["severity"] == "note" and args.quiet:
            continue
        print(
            "{code} [{severity}] {file}{line} {detail}{text}".format(
                code=item["code"],
                severity=item["severity"],
                file=item.get("file", "<registry>"),
                line=f":{item['line']}" if item.get("line") else "",
                detail=item["detail"],
                text=f" | {item['text']}" if item.get("text") else "",
            )
        )
    for note in report.get("notes", []):
        print(f"NOTE {note}")
    for topic in report["topics"]:
        print(
            "TOPIC {policy} status={status} allow={allow} deny={deny} unknown={unknown} scoped={scoped}".format(
                policy=topic["policy"],
                status=topic["status"],
                allow=topic.get("allow_evidence", 0),
                deny=topic.get("deny_evidence", 0),
                unknown=topic.get("unknown_evidence", 0),
                scoped=topic.get("scoped"),
            )
        )
    print(
        json.dumps(
            {
                "check": report["check"],
                "documents_scanned": report["documents_scanned"],
                "policies": len(report["policies"]),
                "finding_count": report.get("finding_count", 0),
                "unknown_count": report["unknown_count"],
                "passed": report["passed"],
            },
            ensure_ascii=False,
        )
    )
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
