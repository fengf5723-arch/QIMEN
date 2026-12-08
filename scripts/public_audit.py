"""Source and archive hygiene. History is retained; local execution state is excluded."""
from __future__ import annotations
import os
import re
from pathlib import Path

LOCAL_DIRS = {'.git', '.venv', 'venv', 'env', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', 'node_modules'}
ROOT_LOCAL = {'work', 'workspace', 'dist', 'build', 'outputs', 'reports', 'tmp', 'temp', '.runtime'}
TEXT = {'.py', '.md', '.json', '.jsonl', '.yaml', '.yml', '.toml', '.cff', '.csv', '.txt', '.ps1', '.sh', '.cmd', '.tex'}
PERSONAL = re.compile(r'(?i)(?:[a-z]:[\\/]+users[\\/]+[^\\/\s"\']+[\\/]|/home/[^/\s]+/)')

def source_files(root: Path):
    for directory, dirs, files in os.walk(root):
        base = Path(directory)
        dirs[:] = sorted(d for d in dirs if d not in LOCAL_DIRS and not d.endswith('.egg-info') and not (base == root and d in ROOT_LOCAL))
        for name in sorted(files):
            p = base / name
            if p.suffix in {'.pyc', '.pyo', '.log'} or name in {'.DS_Store', 'Thumbs.db', 'MANIFEST.json'}:
                continue
            yield p

def audit_source(root: Path):
    issues = []
    for p in source_files(root):
        rel = p.relative_to(root).as_posix()
        if p.is_symlink():
            issues.append({'id': 'SYMLINK', 'path': rel})
        if p.name == '.env' or p.name.startswith('.env.') and p.name != '.env.example':
            issues.append({'id': 'SECRET_ENV', 'path': rel})
        if p.suffix not in TEXT: continue
        try: text = p.read_text(encoding='utf-8-sig')
        except UnicodeError: continue
        text = re.sub(r'https?://[^\s"<>]+', '', text)
        text = text.replace('/home/...', '').replace('C:\\Users\\...', '')
        detectors = {
            'scripts/public_audit.py',
            'scripts/doctor.py',
            'scripts/build_release.py',
            'src/cumcm_lab/qimen_doctor.py',
            'tests/test_public_release.py',
        }
        if rel not in detectors and PERSONAL.search(text):
            issues.append({'id': 'PERSONAL_PATH', 'path': rel})
    return issues
