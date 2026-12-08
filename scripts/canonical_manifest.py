"""Generate and verify the reconstruction inventory without self-referential hashes."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path

EXCLUDED = {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "node_modules"}
GENERATED = {"CANONICAL_MANIFEST.json", "SHA256SUMS.txt", ".codex-plugin/plugin.json",
             "CURRENT_STATE.md", "CONTEXT_INDEX.json", "HANDOFF_COMPACT.md",
             "runtime-local.json", "qimen-local.cmd", "thesis-local.cmd"}
def source_files(root: Path) -> list[Path]:
    selected = [p for p in root.rglob("*") if p.is_file()
        and not any(x in EXCLUDED or x.endswith(".egg-info") for x in p.relative_to(root).parts)
        and p.relative_to(root).parts[0] not in {"work", "outputs", "reports", "dist", "build", "tmp"}
        and (p.relative_to(root).parts[0] != "workspace" or p.relative_to(root).as_posix() == "workspace/README.md")
        and (p.relative_to(root).parts[0] != "skills" or not (root/".codex-plugin/plugin.json").exists())
        and p.suffix not in {".pyc", ".pyo", ".log"}
        and p.relative_to(root).as_posix() not in GENERATED]
    return sorted(selected, key=lambda path: path.relative_to(root).as_posix())
def digest(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()
def project_skill_bytes(name: str, data: bytes) -> bytes:
    if name != "SKILL.md":
        return data
    end=data.find(b"\n---",3)
    assert end >= 0, "Missing Skill frontmatter"
    end=data.find(b"\n",end+1)+1
    note=("\n<!-- Generated installation locator; scientific content below is unchanged. -->\n"
          "Resolve runtime roots through the QIMEN Resource Contract: `BUNDLE_ROOT` is located by the\n"
          "bundle marker resolver (`cumcm_lab.runtime.resources.locate_bundle_root`), never by counting\n"
          "parent directories from this file. See `<BUNDLE_ROOT>/docs/contracts/resource-contract.md`.\n"
          "Use the independent environment created "
          "by `<BUNDLE_ROOT>/scripts/install_canonical.ps1`; its default Windows interpreter is "
          "`<BUNDLE_ROOT>/.venv/Scripts/python.exe`. If `<BUNDLE_ROOT>/runtime-local.json` exists, "
          "use its installed interpreter and the generated `qimen-local.cmd` / `thesis-local.cmd` launchers; "
          "they clear legacy PYTHONPATH and set this candidate resource root.\n\n").encode("utf-8")
    return data[:end]+note+data[end:]

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()
    rows = [{"path":p.relative_to(root).as_posix(), "size":p.stat().st_size, "sha256":digest(p)} for p in source_files(root)]
    skills = sorted(p.parent.name for p in (root/".agents/skills").glob("*/SKILL.md"))
    data = {"schema_version":1,"version":__import__("re").search(r'(?m)^version = "([^"]+)"',(root/"pyproject.toml").read_text(encoding="utf-8")).group(1),"reconstruction":True,
            "provenance":"SOURCE_PROVENANCE.md","skills":skills,
            "frontend_skills":[s for s in skills if s!="qimen-typesetter"],
            "backend_skills":["qimen-typesetter"],"files":rows,
            "self_hash_policy":"Manifest excludes itself and SHA256SUMS; SHA256SUMS includes the manifest but not itself."}
    manifest=root/"CANONICAL_MANIFEST.json"
    if args.verify:
        plugin_root=root.parent
        if root.name == "bundle" and (plugin_root/".codex-plugin/plugin.json").exists():
            plugin=json.loads((plugin_root/".codex-plugin/plugin.json").read_text(encoding="utf-8"))
            assert plugin == json.loads((root/"integrations/codex/plugin.json").read_text(encoding="utf-8")), "Plugin metadata drift"
            generated={p.relative_to(plugin_root/"skills").as_posix():p.read_bytes() for p in (plugin_root/"skills").rglob("*") if p.is_file() and "__pycache__" not in p.parts}
            canonical={p.relative_to(root/".agents/skills").as_posix():project_skill_bytes(p.name,p.read_bytes()) for p in (root/".agents/skills").rglob("*") if p.is_file() and "__pycache__" not in p.parts}
            assert generated == canonical, "Generated plugin Skill projection drift"
        assert json.loads(manifest.read_text(encoding="utf-8")) == data, "Source inventory drift"
        expected="".join(f"{r['sha256']}  {r['path']}\n" for r in rows)+f"{digest(manifest)}  CANONICAL_MANIFEST.json\n"
        assert (root/"SHA256SUMS.txt").read_text(encoding="utf-8")==expected, "Checksum inventory drift"
    else:
        manifest.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8",newline="\n")
        (root/"SHA256SUMS.txt").write_text("".join(f"{r['sha256']}  {r['path']}\n" for r in rows)+f"{digest(manifest)}  CANONICAL_MANIFEST.json\n",encoding="utf-8",newline="\n")
    print(json.dumps({"status":"PASS","files":len(rows),"skills":len(skills)}))
    return 0
if __name__=="__main__":
    raise SystemExit(main())
