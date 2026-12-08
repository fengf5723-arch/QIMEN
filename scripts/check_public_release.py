"""Structural source checks. Full regression and licensing are separate required gates."""
import ast
import json
from _bootstrap import bootstrap_bundle
from public_audit import audit_source, source_files
ROOT=bootstrap_bundle(__file__)

def main():
    issues=audit_source(ROOT)
    skills=sorted((ROOT/'.agents/skills').glob('*/SKILL.md'))
    manifest=json.loads((ROOT/'CANONICAL_MANIFEST.json').read_text(encoding='utf-8'))
    if sorted(p.parent.name for p in skills)!=sorted(manifest['skills']): issues.append({'id':'SKILL_COUNT','path':'.agents/skills'})
    for p in skills:
        text=p.read_text(encoding='utf-8')
        if not p.parent.name.startswith('qimen-') or ('name: '+p.parent.name) not in text:
            issues.append({'id':'SKILL_ID','path':p.relative_to(ROOT).as_posix()})
    for p in source_files(ROOT):
        if p.suffix=='.py':
            try: ast.parse(p.read_text(encoding='utf-8-sig'))
            except SyntaxError: issues.append({'id':'SYNTAX','path':p.relative_to(ROOT).as_posix()})
    print(json.dumps({'STRUCTURE':'PASS' if not issues else 'FAIL','SKILL_COUNT':len(skills),'issues':issues,'LICENSE':'PRESENT_REVIEW_REQUIRED' if (ROOT/'LICENSE').is_file() else 'LICENSE_DECISION_REQUIRED'},indent=2))
    return bool(issues)
if __name__=='__main__': raise SystemExit(main())
