from pathlib import Path
import importlib.util,tempfile,unittest
from scripts.check_release_boundary import audit
from scripts.build_runtime_candidate import selected
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('inventory_demo_test',ROOT/'examples/sequential_inventory/run_demo.py');demo=importlib.util.module_from_spec(spec);spec.loader.exec_module(demo)
class ReleaseProductizationTests(unittest.TestCase):
 def test_inventory_fixture_executes_and_ablation_matches(self):
  with tempfile.TemporaryDirectory() as td:
   results=demo.run(Path(td),artifacts=False)
   self.assertEqual([r['total_cost'] for r in results.values()],[22,10,22])
   self.assertTrue(all(r['steps']==4 and r['DATA_CONSUMED_BY_MODEL'] for r in results.values()))
 def test_public_boundary_rejects_personal_locator(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/'bad.md').write_text('C:'+chr(92)+'Users'+chr(92)+'private-name'+chr(92)+'notes')
   self.assertEqual(audit(root)['PUBLIC_RELEASE_BOUNDARY'],'FAIL')
 def test_runtime_profile_excludes_raw_assets_but_keeps_code(self):
  self.assertFalse(selected('benchmarks/private/world.json'));self.assertFalse(selected('knowledge/problem.pdf'))
  self.assertTrue(selected('src/cumcm_lab/innovation_structure/sequential_handoff.py'));self.assertTrue(selected('examples/sequential_inventory/run_demo.py'))
 def test_runtime_profile_keeps_required_public_resources(self):
  self.assertTrue(selected('knowledge/cumcm-history/index/problems.jsonl'))
  self.assertTrue(selected('docs/assets/showcase/qimen-banner.png'))
  self.assertTrue(selected('.agents/skills/qimen-typesetter/assets/templates/typst/cumcm/template.typ'))
  self.assertFalse(selected('docs/CUMCM_REAL_MODELING_V2_REPORT.md'))
  self.assertFalse(selected('knowledge/cumcm-history/problems/2021/B/raw.docx'))
  self.assertFalse(selected('benchmarks/real-modeling-v2/reflow-oven/source-facts.json'))
if __name__=='__main__':unittest.main()
