"""Public CLI and source boundary checks, independent of private historical runs."""
import os
import subprocess
import sys
import unittest
from pathlib import Path
from scripts.public_audit import audit_source
ROOT=Path(__file__).resolve().parents[1]

class PublicReleaseTests(unittest.TestCase):
    def test_public_help_and_compatibility(self):
        env=os.environ.copy();env['PYTHONPATH']=str(ROOT/'src');env['PYTHONDONTWRITEBYTECODE']='1'
        for module in ['cumcm_lab.qimen_cli','cumcm_lab.cli']:
            run=subprocess.run([sys.executable,'-m',module,'--help'],cwd=ROOT,env=env,capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stderr)
            self.assertIn('prediction',run.stdout)
    def test_source_boundary(self):
        self.assertEqual(audit_source(ROOT),[])
    def test_complete_skill_set(self):
        from scripts.doctor import CORE_SKILLS
        actual={p.parent.name for p in (ROOT/'.agents/skills').glob('*/SKILL.md')}
        self.assertEqual(set(CORE_SKILLS),actual)
        self.assertEqual(len(actual),13)
