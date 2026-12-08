"""Build a runtime-only candidate, preserving excluded historical assets in source."""
from pathlib import Path
import argparse,hashlib,json,shutil,subprocess,sys
try:
 from canonical_manifest import project_skill_bytes
 from check_release_boundary import audit
except ModuleNotFoundError:
 from scripts.canonical_manifest import project_skill_bytes
 from scripts.check_release_boundary import audit
EXCLUDED_PREFIXES=('benchmarks/','knowledge/','evals/','tests/fixtures/nature-handoff/')
PUBLIC_REQUIRED_ASSETS = {'knowledge/cumcm-history/index/methods.jsonl', 'knowledge/cumcm-history/index/risks.jsonl', 'knowledge/cumcm-history/index/fields.jsonl', 'knowledge/cumcm-history/index/inverted-index.json', 'knowledge/cumcm-history/index/validation.jsonl', 'knowledge/cumcm-history/index/questions.jsonl', 'knowledge/cumcm-history/index/README.md', 'knowledge/cumcm-history/index/baselines.jsonl', 'knowledge/cumcm-history/index/attachments.jsonl', 'knowledge/cumcm-history/index/problems.jsonl', 'knowledge/cumcm-history/index/index-metadata.json', 'knowledge/cumcm-history/index/skill-coverage.jsonl', 'knowledge/cumcm-history/competition-group-policy.json'}
INTERNAL_REPORTS = {"docs/CUMCM_REAL_MODELING_V2_REPORT.md"}

def selected(name):
 if name in PUBLIC_REQUIRED_ASSETS:return True
 return name not in INTERNAL_REPORTS and not name.startswith(EXCLUDED_PREFIXES) and Path(name).suffix.lower() not in {'.pdf','.docx','.xlsx','.zip','.7z','.rar'}
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def tree(rows):return hashlib.sha256(json.dumps(rows,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);a=ap.parse_args();root=Path(__file__).resolve().parents[1];out=a.output.resolve();out.mkdir(parents=True,exist_ok=False);bundle=out/'bundle';bundle.mkdir()
 manifest=json.loads((root/'CANONICAL_MANIFEST.json').read_text(encoding='utf-8'));original={r['path']:r['sha256'] for r in manifest['files']};included=[];excluded=[]
 for row in manifest['files']:
  name=row['path'];p=root/name
  if digest(p)!=row['sha256']:raise ValueError('STALE_SOURCE_MANIFEST:'+name)
  if not selected(name):excluded.append(name);continue
  q=bundle/name;q.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,q);included.append(name)
 subprocess.run([sys.executable,'-B',str(bundle/'scripts/canonical_manifest.py'),'--root',str(bundle)],check=True)
 plugin=json.loads((bundle/'integrations/codex/plugin.json').read_text(encoding='utf-8'));(out/'.codex-plugin').mkdir();(out/'.codex-plugin/plugin.json').write_text(json.dumps(plugin,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 for p in (bundle/'.agents/skills').rglob('*'):
  if p.is_file():q=out/'skills'/p.relative_to(bundle/'.agents/skills');q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(project_skill_bytes(p.name,p.read_bytes()))
 boundary=audit(out)
 if boundary['findings']:raise ValueError(json.dumps(boundary))
 rows={p.relative_to(out).as_posix():digest(p) for p in out.rglob('*') if p.is_file()}
 identity={'version':plugin['version'],'SOURCE_TREE_SHA256':tree(original),'RELEASE_TREE_SHA256':tree(rows),'files':rows,'included_source_paths':included,'excluded_source_paths':excluded,'exclusion_policy':'Raw/private competition assets and internal benchmark reports stay in source. Explicitly listed public index metadata and QIMEN-native showcase assets are retained with runtime code and the synthetic demo.','PUBLIC_RELEASE_BOUNDARY':'PASS'}
 (out/'RELEASE_IDENTITY.json').write_text(json.dumps(identity,ensure_ascii=False,indent=2)+'\n',encoding='utf-8');print(json.dumps({'candidate':str(out),'files':len(rows),'excluded':len(excluded),'PUBLIC_RELEASE_BOUNDARY':'PASS'}))
if __name__=='__main__':main()
