"""Runner must preserve failure verdicts while supporting external reports."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from tests.test_gate_scripts import load_gate, ROOT

class RunnerPathsTests(unittest.TestCase):
    def test_external_reports_preserve_injected_failure(self):
        runner=load_gate("check_contracts.py")
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);root=base/"source";(root/"scripts").mkdir(parents=True)
            for i, (_, name) in enumerate(runner.CHECKS):
                code = "import argparse,json\nfrom pathlib import Path\np=argparse.ArgumentParser();p.add_argument('--output');p.add_argument('--root');a=p.parse_args()\nPath(a.output).write_text(json.dumps({'passed':False,'findings':['INJECTED_FAILURE']}))\nraise SystemExit(2)\n" if i==0 else "import argparse,json\nfrom pathlib import Path\np=argparse.ArgumentParser();p.add_argument('--output');a=p.parse_args()\nPath(a.output).write_text(json.dumps({'passed':True,'findings':[]}))\n"
                (root/"scripts"/name).write_text(code)
            reports=base/"reports";summary=base/"summary.json"
            r=subprocess.run([sys.executable,"-B",str(ROOT/"scripts/check_contracts.py"),"--root",str(root),"--output-dir",str(reports),"--summary",str(summary)],capture_output=True,text=True)
            self.assertEqual(r.returncode,1,r.stderr)
            data=json.loads(summary.read_text())
            self.assertEqual(data["checks"],8);self.assertEqual(data["failed"],1);self.assertFalse(data["overall_passed"])
            first=data["results"][0];self.assertEqual(first["returncode"],2);self.assertFalse(first["passed"])
            self.assertTrue(Path(first["report"]).is_absolute())
            self.assertEqual(json.loads(Path(first["report"]).read_text())["findings"],["INJECTED_FAILURE"])
            inside=root/"inside.json"
            gate=runner.run_gate(root/"scripts"/runner.CHECKS[0][1],inside,root)
            self.assertEqual(gate["report"],"inside.json");self.assertEqual(gate["returncode"],2)

    def test_both_workflows_gate_build_and_preserve_reports(self):
        for name in ("ci.yml","release.yml"):
            s=(ROOT/".github/workflows"/name).read_text()
            self.assertLess(s.index("scripts/check_contracts.py"),s.index("scripts/build_release.py"))
            self.assertIn("if: always()",s)
            self.assertNotIn("continue-on-error",s)
