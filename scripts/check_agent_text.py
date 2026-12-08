"""Mechanical lint for agent-facing Markdown (AGENTS.md, skills, references, docs).

Agent instructions rot silently: a renamed script or removed CLI subcommand keeps
being recommended to every agent that reads the text. This checker turns the
objective part of those instructions into executable assertions:

* ``broken-path``      repo paths cited in code spans/links must exist
* ``unknown-command``  ``qimen``/``thesis`` subcommands cited in code must parse
* ``missing-script``   ``python scripts/<x>.py`` citations must exist
* ``unknown-symbol``   backticked ``CamelCase`` / ``UPPER_SNAKE`` / ``snake_case()`` names must exist in code
* ``stale-version``    agent-reachable text must not cite a QIMEN version other than the current one
* ``skill-metadata``   every skill ships ``agents/openai.yaml`` with display name, description and ``$<skill>`` prompt
* ``router-coverage``  qimen-router's routing table names every other skill, and only real skills
* ``forbidden-skill``  retired skill names (scout/prepare) must not come back
* ``shadow-frontmatter`` skill name/description must live only in SKILL.md frontmatter
* ``duplicate-block``  the same paragraph must not be copied across files
* ``budget``           root instruction files stay within a byte budget
* ``unreachable``      every file is cited by an agent entry point or a human README

Usage: python scripts/check_agent_text.py [--json OUT] [--strict]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCOPES = ("AGENTS.md", "CLAUDE.md", "THESIS.md", ".agents/skills", "references", "docs", "integrations")
# Any other root-level agent instruction file is also in scope, so a new one cannot hide from the lint.
ROOT_AGENT_GLOBS = ("AGENT*.md", "GEMINI.md", ".cursorrules", ".cursor/rules/*", ".github/copilot-instructions.md")
ROOT_BUDGETS = {"AGENTS.md": 1024, "CLAUDE.md": 256}
REPO_DIRS = (
    ".agents/", ".github/", "benchmarks/", "config/", "docs/", "evals/", "examples/", "integrations/",
    "knowledge/", "references/", "schemas/", "scripts/", "src/", "templates/", "tests/",
)
ROOT_FILES = {"AGENTS.md", "CLAUDE.md", "THESIS.md", "README.md", "README_ZH.md", "CHANGELOG.md", "LICENSE", "NOTICE",
              "CONTRIBUTING.md", "SECURITY.md", "CODE_OF_CONDUCT.md", "CITATION.cff", "pyproject.toml", "setup.py",
              "MANIFEST.in", "install.ps1", "install.sh", "install.cmd", "qimen.cmd", "start.cmd", "THIRD_PARTY_NOTICE.md"}
FENCE = re.compile(r"```[^\n]*\n(.*?)```", re.S)
SPAN = re.compile(r"`([^`\n]+)`")
LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)]*)?\)")
PATHLIKE = re.compile(r"(?<![\w<{$.-])((?:\.agents|\.github|[a-z_]+)/[\w./-]*\w)(?![\w*./-])")
CMD = re.compile(r"(?:^|[\s;|(`])(qimen|thesis)(?:-local\.cmd|\.cmd)?\s+([a-z][\w-]*)(?:\s+([a-z][\w-]*))?", re.M)
SCRIPT = re.compile(r"python[\w.]*\s+(?:-[A-Za-z]\s+)*(scripts/[\w./-]+\.py)")
CAMEL = re.compile(r"^[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+$")
UPPER_SNAKE = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$")
CALL = re.compile(r"^([a-z_][a-z0-9]*_[a-z0-9_]+)\(")
VERSION = re.compile(r"(?:QIMEN\s*|(?<![\w.])v)(\d+\.\d+\.\d+)|(\d+\.\d+\.\d+)\s*(?:版|release|baseline|基线)")
EXTERNAL_SYMBOLS = {"MaxTime"}  # third-party API names (MATLAB optimoptions) cited on purpose
FORBIDDEN_SKILLS = ("qimen-scout", "qimen-prepare")
CODE_SUFFIXES = (".py", ".json", ".yaml", ".yml", ".toml", ".tex", ".typ", ".cls", ".sty", ".ps1", ".cmd")
PLACEHOLDER = re.compile(r"[<>*{}$]|\.\.\.|…|YYYY|XXX")


def agent_text_files(root: Path = ROOT) -> list[Path]:
    files: list[Path] = []
    for scope in SCOPES:
        target = root / scope
        if target.is_file():
            files.append(target)
        elif target.is_dir():
            files.extend(sorted(p for p in target.rglob("*.md") if p.is_file()))
    for pattern in ROOT_AGENT_GLOBS:
        files.extend(p for p in sorted(root.glob(pattern)) if p.is_file() and p not in files)
    return files


def _code_regions(text: str) -> list[str]:
    regions = [m.group(1) for m in FENCE.finditer(text)]
    stripped = FENCE.sub("", text)
    regions.extend(m.group(1) for m in SPAN.finditer(stripped))
    return regions


def _line_of(text: str, needle: str) -> int:
    idx = text.find(needle)
    return text.count("\n", 0, idx) + 1 if idx >= 0 else 0


def _skill_dir(path: Path, root: Path) -> Path | None:
    rel = path.relative_to(root).parts
    if len(rel) >= 3 and rel[0] == ".agents" and rel[1] == "skills":
        return root.joinpath(*rel[:3])
    return None


def _resolves(candidate: str, path: Path, root: Path) -> bool:
    candidate = candidate.rstrip(".,:;)").removeprefix("./")
    bases = [path.parent, root]
    skill = _skill_dir(path, root)
    if skill is not None:
        bases.insert(1, skill)
    for base in bases:
        target = (base / candidate)
        if target.exists():
            return True
    return False


def check_paths(path: Path, text: str, root: Path) -> list[dict]:
    findings: list[dict] = []
    seen: set[str] = set()
    cited: list[str] = []
    for region in _code_regions(text):
        cited.extend(m.group(1) for m in PATHLIKE.finditer(region))
        token = region.strip()
        if token in ROOT_FILES:
            cited.append(token)
    cited.extend(m.group(1) for m in LINK.finditer(text) if not m.group(1).startswith(("http", "mailto:", "file:")))
    skill = _skill_dir(path, root)
    for raw in cited:
        cand = raw.strip().rstrip(".,:;)")
        if cand in seen or PLACEHOLDER.search(cand):
            continue
        seen.add(cand)
        is_link = f"]({raw}" in text
        repo_rooted = cand.startswith(REPO_DIRS) or cand in ROOT_FILES
        skill_local = skill is not None and cand.startswith(("references/", "assets/", "scripts/", "agents/"))
        if not (is_link or repo_rooted or skill_local):
            continue
        if not _resolves(cand, path, root):
            findings.append({"rule": "broken-path", "file": _rel(path, root), "line": _line_of(text, raw), "detail": cand})
    return findings


def _help_text(argv: list[str], root: Path) -> tuple[int, str]:
    env = dict(os.environ, PYTHONPATH=str(root / "src"), PYTHONDONTWRITEBYTECODE="1", QIMEN_NO_AUTO_TRACE="1")
    module = "cumcm_lab.qimen_cli" if argv[0] == "qimen" else "cumcm_lab.thesis.cli"
    try:
        proc = subprocess.run([sys.executable, "-B", "-m", module, *argv[1:], "--help"], cwd=root, env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    except subprocess.TimeoutExpired:
        return 124, ""
    return proc.returncode, proc.stdout + proc.stderr


def _choices(help_text: str) -> set[str] | None:
    match = re.search(r"\{([\w,-]+)\}", help_text)
    return set(match.group(1).split(",")) if match else None


def check_commands(files: dict[Path, str], root: Path, stats: dict | None = None) -> list[dict]:
    mentions: dict[tuple[str, ...], list[tuple[Path, int]]] = defaultdict(list)
    scripts: dict[str, list[tuple[Path, int]]] = defaultdict(list)
    for path, text in files.items():
        for region in _code_regions(text):
            for m in CMD.finditer(region):
                key = tuple(x for x in m.groups() if x)
                mentions[key].append((path, _line_of(text, m.group(0).strip())))
            for m in SCRIPT.finditer(region):
                scripts[m.group(1)].append((path, _line_of(text, m.group(1))))
    findings: list[dict] = []
    if stats is not None:
        stats["commands_checked"] = len(mentions)
        stats["scripts_checked"] = len(scripts)
    tops = sorted({k[:2] for k in mentions})
    with ThreadPoolExecutor(max_workers=8) as pool:
        top_help = dict(zip(tops, pool.map(lambda k: _help_text(list(k), root), tops)))
    for key, where in sorted(mentions.items()):
        rc, text = top_help[key[:2]]
        bad = rc != 0
        if not bad and len(key) == 3:
            choices = _choices(text)
            bad = choices is not None and key[2] not in choices
        if bad:
            for path, line in where:
                findings.append({"rule": "unknown-command", "file": _rel(path, root), "line": line, "detail": " ".join(key)})
    for script, where in sorted(scripts.items()):
        if not (root / script).is_file():
            for path, line in where:
                findings.append({"rule": "missing-script", "file": _rel(path, root), "line": line, "detail": script})
    return findings


def _paragraphs(text: str) -> list[str]:
    body = FENCE.sub("", text)
    return [p for p in re.split(r"\n\s*\n", body) if p.strip()]


def _norm(par: str) -> str:
    return re.sub(r"[\s>*#`_|-]+", "", par).lower()


def check_duplicates(files: dict[Path, str], root: Path, min_chars: int = 160) -> list[dict]:
    owners: dict[str, list[tuple[Path, str]]] = defaultdict(list)
    for path, text in files.items():
        for par in _paragraphs(text):
            norm = _norm(par)
            if len(norm) >= min_chars:
                owners[hashlib.sha1(norm.encode()).hexdigest()].append((path, par))
    findings = []
    for group in owners.values():
        paths = sorted({_rel(p, root) for p, _ in group})
        if len(paths) > 1:
            first = group[0][1].strip().splitlines()[0][:80]
            findings.append({"rule": "duplicate-block", "file": paths[0], "line": 0,
                             "detail": f"{len(group[0][1].encode('utf-8'))} bytes copied in {len(paths)} files: {', '.join(paths)} :: {first}"})
    return findings


def _code_identifiers(root: Path) -> tuple[set[str], set[str]]:
    """Return identifiers in code plus f-string suffixes such as ``_READY`` in ``f"{prefix}_READY"``."""
    names: set[str] = set()
    suffixes: set[str] = set()
    for top in ("src", "scripts", "schemas", "config", "templates", ".agents", "integrations", "tests"):
        base = root / top
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if path.is_file() and path.suffix in CODE_SUFFIXES:
                text = path.read_text(encoding="utf-8", errors="ignore")
                names.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", text))
                suffixes.update(re.findall(r"\}(_[A-Z][A-Z0-9_]*)", text))
    return names, suffixes


def check_symbols(files: dict[Path, str], root: Path) -> list[dict]:
    names, suffixes = _code_identifiers(root)
    known = names | EXTERNAL_SYMBOLS

    def defined(name: str) -> bool:
        return name in known or (UPPER_SNAKE.match(name) is not None and any(name.endswith(s) for s in suffixes))

    findings = []
    for path, text in files.items():
        seen: set[str] = set()
        for region in _code_regions(text):
            token = region.strip()
            call = CALL.match(token)
            name = call.group(1) if call else token if (CAMEL.match(token) or UPPER_SNAKE.match(token)) else None
            if name and not defined(name) and name not in seen:
                seen.add(name)
                findings.append({"rule": "unknown-symbol", "file": _rel(path, root), "line": _line_of(text, token),
                                 "detail": f"{name} is not defined anywhere in code, schemas or config"})
    return findings


def current_version(root: Path) -> str:
    match = re.search(r'^version\s*=\s*"([^"]+)"', (root / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    return match.group(1) if match else ""


def check_versions(files: dict[Path, str], agent_paths: set[str], root: Path) -> list[dict]:
    current = current_version(root)
    findings = []
    for path, text in files.items():
        if _rel(path, root) not in agent_paths:
            continue
        for match in VERSION.finditer(text):
            version = match.group(1) or match.group(2)
            if version != current:
                findings.append({"rule": "stale-version", "file": _rel(path, root),
                                 "line": text.count("\n", 0, match.start()) + 1,
                                 "detail": f"cites {match.group(0)!r}; current release is {current}"})
    return findings


def _skills(root: Path) -> list[Path]:
    base = root / ".agents" / "skills"
    return sorted(p for p in base.iterdir() if (p / "SKILL.md").is_file()) if base.is_dir() else []


def check_skills(root: Path) -> list[dict]:
    findings = []
    skills = _skills(root)
    for skill in skills:
        meta = skill / "agents" / "openai.yaml"
        text = meta.read_text(encoding="utf-8") if meta.is_file() else ""
        fields = dict(re.findall(r'^\s+(display_name|short_description|default_prompt):\s*"([^"]*)"', text, re.M))
        problems = [k for k in ("display_name", "short_description", "default_prompt") if not fields.get(k, "").strip()]
        if fields.get("default_prompt") and f"${skill.name}" not in fields["default_prompt"]:
            problems.append(f"default_prompt does not invoke ${skill.name}")
        for problem in problems:
            findings.append({"rule": "skill-metadata", "file": _rel(meta, root), "line": 0, "detail": problem})
    router = root / ".agents" / "skills" / "qimen-router" / "SKILL.md"
    if router.is_file():
        table = set(re.findall(r"^\|[^|\n]+\|\s*(qimen-[a-z]+)\s*\|", router.read_text(encoding="utf-8"), re.M))
        names = {s.name for s in skills} - {"qimen-router"}
        for missing in sorted(names - table):
            findings.append({"rule": "router-coverage", "file": _rel(router, root), "line": 0, "detail": f"routing table omits {missing}"})
        for ghost in sorted(table - names):
            findings.append({"rule": "router-coverage", "file": _rel(router, root), "line": 0, "detail": f"routes to non-existent {ghost}"})
    for name in FORBIDDEN_SKILLS:
        if (root / ".agents" / "skills" / name).exists():
            findings.append({"rule": "forbidden-skill", "file": f".agents/skills/{name}", "line": 0, "detail": "retired skill reintroduced"})
    # A skill's trigger description lives only in SKILL.md frontmatter; copies elsewhere drift (13 did).
    for skill in skills:
        for ref in sorted(skill.rglob("*.md")):
            if ref.name == "SKILL.md":
                continue
            text = ref.read_text(encoding="utf-8", errors="replace")
            match = re.search(r"^(name:\s*qimen-[a-z]+|description:\s*\")", text, re.M)
            if match:
                findings.append({"rule": "shadow-frontmatter", "file": _rel(ref, root), "line": _line_of(text, match.group(0)),
                                 "detail": "skill name/description copied outside SKILL.md frontmatter"})
    return findings


def check_budgets(root: Path) -> list[dict]:
    findings = []
    for name, limit in ROOT_BUDGETS.items():
        target = root / name
        if target.is_file() and target.stat().st_size > limit:
            findings.append({"rule": "budget", "file": name, "line": 0, "detail": f"{target.stat().st_size} > {limit} bytes"})
    return findings


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


AGENT_ENTRY_EXTRAS = ("references/routing-index.yaml", "references/rules/rules-index.yaml")
HUMAN_ENTRIES = ("README.md", "README_ZH.md", "CONTRIBUTING.md")


def _walk(seeds: dict[Path, str], files: dict[Path, str], root: Path) -> set[Path]:
    by_rel = {_rel(p, root): p for p in files}
    seen: set[Path] = set()
    queue = list(seeds.items())
    while queue:
        path, text = queue.pop()
        cited = [m.group(1) for r in _code_regions(text) for m in PATHLIKE.finditer(r)]
        cited += [m.group(1) for m in PATHLIKE.finditer(text)] if path.suffix in {".yaml", ".yml"} else []
        cited += [m.group(1) for m in LINK.finditer(text)]
        for raw in cited:
            cand = raw.strip().rstrip(".,:;)").removeprefix("./")
            for base in (path.parent, _skill_dir(path, root) or root, root):
                try:
                    rel = (base / cand).resolve().relative_to(root.resolve()).as_posix()
                except ValueError:
                    continue
                hit = by_rel.get(rel)
                if hit is not None:
                    if hit not in seen:
                        seen.add(hit)
                        queue.append((hit, files[hit]))
                    break
    return seen


def reachability(files: dict[Path, str], root: Path) -> dict[str, list[str]]:
    """Classify agent-text files by who can discover them by following citations.

    agent: reachable from AGENTS.md / CLAUDE.md / any SKILL.md / routing indexes.
    human_only: reachable only from README / CONTRIBUTING (tutorials, reports).
    unreachable: nobody cites it, so no agent or reader will find it.
    """
    entries = {p: t for p, t in files.items() if p.name == "SKILL.md" or _rel(p, root) in {"AGENTS.md", "CLAUDE.md"}}
    for extra in AGENT_ENTRY_EXTRAS:
        if (root / extra).is_file():
            entries[root / extra] = (root / extra).read_text(encoding="utf-8", errors="replace")
    agent = _walk(entries, files, root) | {p for p in entries if p in files}
    humans = {root / h: (root / h).read_text(encoding="utf-8", errors="replace") for h in HUMAN_ENTRIES if (root / h).is_file()}
    humans.update({p: t for p, t in files.items() if p.name == "README.md"})  # READMEs are human-facing by convention
    human = (_walk(humans, files, root) | {p for p in humans if p in files}) - agent
    return {
        "agent": sorted(_rel(p, root) for p in agent),
        "human_only": sorted(_rel(p, root) for p in human),
        "unreachable": sorted(_rel(p, root) for p in files if p not in agent and p not in human),
    }


def run(root: Path = ROOT, commands: bool = True) -> dict:
    files = {p: p.read_text(encoding="utf-8", errors="replace") for p in agent_text_files(root)}
    findings: list[dict] = []
    stats: dict = {}
    for path, text in files.items():
        findings.extend(check_paths(path, text, root))
    if commands:
        findings.extend(check_commands(files, root, stats))
    reach = reachability(files, root)
    findings.extend(check_symbols(files, root))
    findings.extend(check_versions(files, set(reach["agent"]), root))
    findings.extend(check_skills(root))
    findings.extend(check_duplicates(files, root))
    findings.extend(check_budgets(root))
    findings.extend({"rule": "unreachable", "file": rel, "line": 0, "detail": "no agent entry point or README cites this file"}
                    for rel in reach["unreachable"])
    counts: dict[str, int] = defaultdict(int)
    for item in findings:
        counts[item["rule"]] += 1
    return {
        "status": "PASS" if not findings else "FAIL",
        "files": len(files),
        "bytes": sum(len(t.encode("utf-8")) for t in files.values()),
        "counts": dict(counts),
        "stats": stats,
        "reachability": reach,
        "findings": findings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", type=Path)
    parser.add_argument("--no-commands", action="store_true", help="skip CLI --help probes")
    parser.add_argument("--strict", action="store_true", help="exit 1 on any finding")
    args = parser.parse_args(argv)
    report = run(ROOT, commands=not args.no_commands)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for item in report["findings"]:
        print(f"{item['rule']:16} {item['file']}:{item['line']}  {item['detail']}")
    print(json.dumps({k: report[k] for k in ("status", "files", "bytes", "counts", "stats")}, ensure_ascii=False))
    reach = report["reachability"]
    print(f"agent-reachable={len(reach['agent'])} human-only={len(reach['human_only'])} unreachable={len(reach['unreachable'])}")
    return 1 if args.strict and report["findings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
