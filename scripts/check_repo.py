"""One-stop QIMEN 2.0.0 repository gate: AST/imports/cycles, LOC budget, docs/skills/CLI, and hygiene."""
from __future__ import annotations
import argparse, ast, json, pathlib, re
import yaml

V144_LINES, LINE_BUDGET = 142_896, 14_500
SKILLS = ("qimen-router", "qimen-selection", "qimen-analysis", "qimen-insight", "qimen-modeling", "qimen-experiment", "qimen-figure", "qimen-argument", "qimen-trust", "qimen-typesetter", "qimen-review", "qimen-delivery", "qimen-coach")
REF_CARDS = ("modeling-and-baselines.md", "figure-and-visual-rules.md", "writing-and-deai.md", "typesetting-and-delivery.md")
QIMEN_CMDS: dict[str, set[str] | None] = {"doctor": None, "smoke": None, "report": None, "timeline": None, "trace": None, "manifest": {"collect"}, "figure": {"list", "render", "audit"}, "delivery": {"pack"}, "conference": {"convert", "audit"}, "paper": {"deai", "check", "lint", "visual-audit", "qa", "export-typst", "export-docx", "export-latex", "to-conference"}, **{k: {"run"} for k in ("prediction", "optimization", "evaluation", "statistics", "mechanistic")}}
THESIS_CMDS = {"init", "derive", "build", "status"}
RETIRED = ("paper prepare", "paper enhance", "paper init-pack", "paper realize-sections", "paper summary-table", "solve --profile", "competition select-topic", "handoff.yaml", "Claim Ledger", "claim-ledger", "search_cumcm_history.py", "find_similar_problems.py", "plan_figures.py", "check_agent_text.py", "check_structure.py", "knowledge/cumcm-history")
SKIP_DIRS = {".git", ".venv", "work", "workspace", "build", "dist", "reports"}
GEN_REFS = {"qimen-local.cmd", "thesis-local.cmd", "runtime-local.json", ".venv/Scripts/python.exe"}
PERSONAL_RE = re.compile(r"[A-Za-z]:[/\\][Uu]sers[/\\][A-Za-z0-9._-]+|/(?:Users|home)/(?!runner\b)[A-Za-z0-9._-]+")
LINK_RE, BUNDLE_RE = re.compile(r"\]\(([^)]+)\)"), re.compile(r"<BUNDLE_ROOT>/([A-Za-z0-9_.\-/]+)")
CODE_RE = re.compile(r"```[^\n]*\n(.*?)```|`([^`\n]+)`", re.S)
CLI_RE = re.compile(r"(?:^|[\s(;|&])(qimen|cumcm-lab|qimen-local\.cmd|thesis|thesis-local\.cmd)\s+([a-z][a-z0-9_|\\-]*)(?:\s+([^\s`\"')]+))?")
TEXT_EXTS = {".py", ".md", ".yaml", ".yml", ".toml", ".json", ".cff", ".ps1", ".sh", ".cmd", ".tex", ".typ", ".sty", ".cls"}


def check_src_ast(root: pathlib.Path) -> tuple[list[str], int, int]:
    src, mods, pkgs, trees, defs, errs = root / "src", {}, set(), {}, {}, []
    py_files = [p for p in sorted(src.rglob("*.py")) if "__pycache__" not in p.parts]
    pkg_files = [p for p in py_files if "cumcm_lab" in p.parts]
    total_lines = sum(len(p.read_text(encoding="utf-8", errors="replace").splitlines()) for p in pkg_files)
    for p in py_files:
        parts = list(p.relative_to(src).with_suffix("").parts)
        m = ".".join(parts[:-1]) if parts[-1] == "__init__" else ".".join(parts)
        if parts[-1] == "__init__": pkgs.add(m)
        mods[m] = p
        try:
            trees[m] = tree = ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
            exp = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
            exp |= {a.asname or a.name.split(".")[0] for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
            exp |= {x.id for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign)) for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) for x in ast.walk(t) if isinstance(x, ast.Name)}
            defs[m] = exp
        except SyntaxError as exc: errs.append(f"SYNTAX {p.relative_to(root).as_posix()}:{exc.lineno}: {exc.msg}")
    edges: dict[str, set[str]] = {m: set() for m in mods}

    def walk(node: ast.AST, cur: str, pkg: str, deferred: bool = False) -> None:
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)): walk(ch, cur, pkg, True)
            elif isinstance(ch, ast.If):
                tc = deferred or any(getattr(x, "id", getattr(x, "attr", "")) == "TYPE_CHECKING" for x in ast.walk(ch.test))
                for s in ch.body: walk(s, cur, pkg, tc)
                for s in ch.orelse: walk(s, cur, pkg, deferred)
            elif isinstance(ch, ast.Import):
                for a in (a for a in ch.names if a.name == "cumcm_lab" or a.name.startswith("cumcm_lab.")):
                    if a.name not in mods: errs.append(f"IMPORT {cur}:{ch.lineno} -> {a.name}")
                    elif not deferred and a.name != cur: edges[cur].add(a.name)
            elif isinstance(ch, ast.ImportFrom):
                base, anc = ch.module or "", pkg.split(".")
                if ch.level and ch.level - 1 > len(anc): errs.append(f"IMPORT {cur}:{ch.lineno} invalid level"); continue
                if ch.level: base = f"{pref}.{base}" if (pref := ".".join(anc[: len(anc) - (ch.level - 1)])) and base else (pref or base)
                if base == "cumcm_lab" or base.startswith("cumcm_lab."):
                    if base not in mods: errs.append(f"IMPORT {cur}:{ch.lineno} -> {base}")
                    else:
                        for a in ch.names:
                            tgt = sub if (sub := f"{base}.{a.name}") in mods else base
                            if tgt == base and base in trees and a.name != "*" and not ({"__getattr__", a.name} & defs.get(base, set())):
                                errs.append(f"SYMBOL {cur}:{ch.lineno} -> {base}.{a.name}")
                            if not deferred and tgt != cur: edges[cur].add(tgt)
            else: walk(ch, cur, pkg, deferred)

    for m, tree in trees.items(): walk(tree, m, m if m in pkgs else m.rsplit(".", 1)[0])
    idx, low, st, on, step = {}, {}, [], set(), [0]
    def scc(v: str) -> None:
        idx[v] = low[v] = step[0]; step[0] += 1; st.append(v); on.add(v)
        for w in edges.get(v, ()):
            if w not in idx: scc(w); low[v] = min(low[v], low[w])
            elif w in on: low[v] = min(low[v], idx[w])
        if low[v] == idx[v]:
            comp: list[str] = []
            while st:
                x = st.pop(); on.remove(x); comp.append(x)
                if x == v: break
            if len(comp) > 1 or any(v in edges.get(v, ()) for v in comp): errs.append(f"CYCLE {' -> '.join(reversed(comp))}")
    for m in edges:
        if m not in idx: scc(m)
    return errs, len(pkg_files), total_lines


def _check_cli(snippet: str, label: str, errs: list[str]) -> None:
    for line in (ln for ln in snippet.splitlines() if not ln.lstrip().startswith("#")):
        for m in CLI_RE.finditer(line):
            prog, c1s, raw_c2 = m.group(1), m.group(2).replace("\\|", "|").split("|"), (m.group(3) or "").replace("\\|", "|")
            for c1 in filter(None, c1s):
                if prog.startswith("thesis") and c1 not in THESIS_CMDS: errs.append(f"CLI {label}: thesis {c1}")
                elif not prog.startswith("thesis") and c1 not in QIMEN_CMDS: errs.append(f"CLI {label}: qimen {c1}")
                elif not prog.startswith("thesis") and QIMEN_CMDS[c1] and re.match(r"^[a-z][a-z0-9_|-]*$", raw_c2):
                    errs.extend(f"CLI {label}: qimen {c1} {c2}" for c2 in filter(None, raw_c2.split("|")) if c2 not in QIMEN_CMDS[c1])


def check_docs_and_hygiene(root: pathlib.Path) -> tuple[list[str], int, list[str]]:
    doc_errs, hy_errs = [], []
    ag_bytes = len((root / "AGENTS.md").read_bytes()) if (root / "AGENTS.md").is_file() else 999_999
    if ag_bytes >= 1024: doc_errs.append(f"AGENTS.md={ag_bytes}B (>=1024B)")
    for s in SKILLS:
        sm, oy = root / ".agents/skills" / s / "SKILL.md", root / ".agents/skills" / s / "agents/openai.yaml"
        if not (sm.is_file() and oy.is_file()): doc_errs.append(f"SKILL_MISSING {s}"); continue
        txt = sm.read_text(encoding="utf-8")
        if not txt.startswith("---\n") or f"name: {s}" not in txt.split("---", 2)[1] or not (25 <= len(txt.splitlines()) <= 45):
            doc_errs.append(f"SKILL_CONTRACT {s} (lines={len(txt.splitlines())})")
    doc_errs.extend(f"REF_CARD {c}" for c in REF_CARDS if not (cp := root / "references" / c).is_file() or len(cp.read_text(encoding="utf-8").splitlines()) > 100)
    ri = root / "references/routing-index.yaml"
    routes = (yaml.safe_load(ri.read_text(encoding="utf-8")) or {}).get("routes", {}) if ri.is_file() else {}
    for rname, cfg in routes.items():
        doc_errs.extend(f"ROUTE_PATH {rname}:{rel}" for rel in [cfg.get("skill", ""), *(cfg.get("primary_files") or [])] if not rel or not (root / rel).is_file())
        for cmd in cfg.get("commands") or []: _check_cli(str(cmd), f"routing:{rname}", doc_errs)
    doc_errs.extend(f"UNROUTED {s}" for s in SKILLS if f".agents/skills/{s}/SKILL.md" not in {c.get("skill", "") for c in routes.values()})
    mds = [*(root / n for n in ("AGENTS.md", "THESIS.md", "README.md", "README_ZH.md") if (root / n).is_file()),
           *sorted((root / "docs").glob("*.md")), *sorted((root / "references").glob("*.md")), *sorted((root / ".agents/skills").glob("*/SKILL.md"))]
    for mp in mds:
        rel_m, txt = mp.relative_to(root).as_posix(), mp.read_text(encoding="utf-8")
        doc_errs.extend(f"RETIRED {rel_m}: {tok}" for tok in RETIRED if tok in txt)
        doc_errs.extend(f"BUNDLE_PATH {rel_m}: {c}" for br in BUNDLE_RE.findall(txt) if (c := br.rstrip(".,;:)")) not in GEN_REFS and not (root / c).exists())
        doc_errs.extend(f"LINK {rel_m}: {tp}" for lk in LINK_RE.findall(txt) if not lk.startswith(("http://", "https://", "mailto:", "#", "<")) and (tp := lk.split("#", 1)[0].strip()) and not (mp.parent / tp).resolve().exists())
        for blk, spn in CODE_RE.findall(txt): _check_cli(blk or spn, rel_m, doc_errs)
    for p in root.rglob("*"):
        if set(p.relative_to(root).parts) & SKIP_DIRS: continue
        if p.name == "__pycache__" or p.suffix in {".pyc", ".pyo"}: hy_errs.append(f"PYCACHE {p.relative_to(root).as_posix()}")
        elif p.is_file() and p.suffix in TEXT_EXTS: hy_errs.extend(f"PERSONAL_PATH {p.relative_to(root).as_posix()}: {h}" for h in PERSONAL_RE.findall(p.read_text(encoding="utf-8", errors="ignore")))
    return doc_errs, ag_bytes, hy_errs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="QIMEN 2.0.0 repository gate")
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[1])
    ap.add_argument("--skip-line-budget", action="store_true"); ap.add_argument("--json", action="store_true", dest="as_json")
    ns = ap.parse_args(argv); root = ns.root.resolve()
    ast_errs, n_files, n_lines = check_src_ast(root)
    ratio, loc_ok = V144_LINES / max(n_lines, 1), (ns.skip_line_budget or n_lines <= LINE_BUDGET)
    doc_errs, ag_bytes, hy_errs = check_docs_and_hygiene(root)
    ok = not ast_errs and loc_ok and not doc_errs and not hy_errs
    if ns.as_json: print(json.dumps({"ok": ok, "src_files": n_files, "src_lines": n_lines, "reduction_vs_144": round(ratio, 2), "agents_md_bytes": ag_bytes, "ast_errors": ast_errs, "doc_errors": doc_errs, "hygiene_errors": hy_errs}, ensure_ascii=False, indent=2))
    else:
        print(f"[{'PASS' if not ast_errs else 'FAIL'}] 1. src/ AST, internal imports & zero cycles (errors={len(ast_errs)})\n[{'SKIP' if (ns.skip_line_budget and n_lines > LINE_BUDGET) else ('PASS' if n_lines <= LINE_BUDGET else 'FAIL')}] 2. src/cumcm_lab LOC: {n_files} files, {n_lines:,}/{LINE_BUDGET:,} lines ({ratio:.2f}x smaller vs 1.4.4's {V144_LINES:,})\n[{'PASS' if not doc_errs else 'FAIL'}] 3. Docs/Skills/CLI: AGENTS.md={ag_bytes}B (<1024B), skills={len(SKILLS)}, errors={len(doc_errs)}\n[{'PASS' if not hy_errs else 'FAIL'}] 4. Privacy & __pycache__ hygiene (errors={len(hy_errs)})")
        for e in [*ast_errs, *([] if loc_ok else [f"LOC_BUDGET {n_lines} > {LINE_BUDGET}"]), *doc_errs, *hy_errs][:30]: print(f"  - {e}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
