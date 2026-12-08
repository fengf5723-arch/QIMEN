"""Privacy boundary for a selected release tree; licensing is a separate gate."""
from pathlib import Path
import argparse,json,re
TEXT={'.md','.py','.json','.jsonl','.yaml','.yml','.toml','.txt','.csv','.ps1','.cmd','.tex'}
PATH_RE=re.compile(r'(?i)(?:[a-z]:[\\/]+(?:Users[\\/]+(?!\.\.\.)[^\\/\s\"\'|()\[\]{}?*+^$<>]+[\\/]|Codex[\\/]|QIMEN[\\/]+tmp[\\/])|/' r'home/(?!\.\.\.)[A-Za-z0-9_.-]+/)')
SECRETS=[re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),re.compile(r'\bgh[pousr]_[A-Za-z0-9]{30,}\b'),re.compile(r'\bsk-[A-Za-z0-9_-]{32,}\b'),re.compile(r'\bAKIA[0-9A-Z]{16}\b')]
SKIP={'.git','.venv','.runtime','__pycache__','.pytest_cache','.ruff_cache','node_modules','work','tmp','outputs','reports','build','dist'}
def audit(root,paths=None):
 findings=[];count=0
 for p in paths if paths is not None else root.rglob('*'):
  if not p.is_file() or any(x in SKIP for x in p.relative_to(root).parts):continue
  count+=1;rel=p.relative_to(root).as_posix()
  if p.name=='.env' or p.suffix.lower() in {'.key','.pem'}:findings.append({'code':'CREDENTIAL_FILE','path':rel})
  if p.stat().st_size>10_000_000:findings.append({'code':'LARGE_FILE_REVIEW','path':rel})
  if p.suffix.lower() not in TEXT:continue
  text=p.read_text(encoding='utf-8-sig',errors='replace')
  for i,line in enumerate(text.splitlines(),1):
   # URLs are not filesystem locators; regex detectors contain patterns, not addresses.
   scan=re.sub(r'https?://[^\s\"<>]+','',line)
   if PATH_RE.search(scan):findings.append({'code':'PERSONAL_PATH','path':rel,'line':i})
   if any(pat.search(line) for pat in SECRETS):findings.append({'code':'SECRET_PATTERN','path':rel,'line':i})
 return {'PUBLIC_RELEASE_BOUNDARY':'PASS' if not findings else 'FAIL','files_scanned':count,'findings':findings,'scope':'file contents and privacy; redistribution license is checked separately'}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--root',type=Path,required=True);ap.add_argument('--output',type=Path,required=True);a=ap.parse_args();r=audit(a.root.resolve());a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(r,indent=2)+'\n',encoding='utf-8');print(json.dumps(r));return 0 if not r['findings'] else 1
if __name__=='__main__':raise SystemExit(main())
