"""Beginner presentation checks; no scientific engine changes."""
from pathlib import Path
import csv, json, os, re, subprocess, sys, tempfile, types, unittest
from unittest.mock import patch
from tests.test_release_productization import demo
from cumcm_lab.innovation_structure.modeling_handoff import load_handoff, validate_handoff
ROOT=Path(__file__).resolve().parents[1]

class BeginnerUXTests(unittest.TestCase):
 def test_results_only_cli_keeps_receipts_and_truthful_summary(self):
  with tempfile.TemporaryDirectory() as folder:
   project=Path(folder)/'中文项目'
   result=subprocess.run([sys.executable,'-B',str(ROOT/'examples/sequential_inventory/run_demo.py'),'--project',str(project),'--results-only'],capture_output=True,text=True,encoding='utf-8')
   self.assertEqual(result.returncode,0,result.stderr)
   self.assertFalse((project/'artifacts').exists())
   self.assertIn('用户结果',result.stdout)
   user=project/'用户结果'
   self.assertEqual(sorted(p.name for p in user.iterdir()),['00_开始这里','01_题目与模型','02_实验结果','03_图表','04_论文','05_支撑材料','06_检查报告'])
   with (user/'02_实验结果/实验结果.csv').open(encoding='utf-8-sig',newline='') as f:csv_rows=list(csv.DictReader(f))
   self.assertEqual([r['方案'] for r in csv_rows],['对照方案','改进方案','消融对比'])
   self.assertEqual([float(r['总费用']) for r in csv_rows],[22,10,22])
   for p in user.rglob('*.md'):
    for target in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8')):self.assertTrue((p.parent/target).is_file(),(p,target))
   self.assertIn('未运行',(user/'04_论文/论文文件.md').read_text(encoding='utf-8'))
   self.assertIn('未执行',(user/'02_实验结果/稳健性检查/检查说明.md').read_text(encoding='utf-8'))
   self.assertEqual(list(user.rglob('*.pdf')),[])
   self.assertTrue((project/'handoff.json').exists())
   self.assertTrue((project/'handoff.yaml').exists())
   summary=(project/'summary.md').read_text(encoding='utf-8')
   self.assertIn('稳健性检查：本 Demo 未执行',summary)
   self.assertIn('图表和论文示例：本次未运行',summary)
   rows=json.loads((project/'results.json').read_text())['results']
   self.assertEqual([rows[k]['total_cost'] for k in ['fixed-target','demand-following','no-adaptation']],[22,10,22])
   self.assertTrue(all(r['MODEL_EXECUTABLE'] and r['DATA_CONSUMED_BY_MODEL'] for r in rows.values()))
   for target in re.findall(r'\]\(([^)]+)\)',summary):self.assertTrue((project/target).is_file(),target)
 def test_render_failure_keeps_results_without_claiming_success(self):
  with tempfile.TemporaryDirectory() as folder:
   project=Path(folder)
   def fail(*args):raise RuntimeError('render unavailable')
   with patch.dict(sys.modules,{'artifact_demo':types.SimpleNamespace(build_artifacts=fail)}):
    with self.assertRaisesRegex(RuntimeError,'render unavailable'):demo.run(project)
   summary=(project/'summary.md').read_text(encoding='utf-8')
   self.assertIn('❌ 图表或文档生成未完成',summary)
   self.assertNotIn('✅ 图表、摘要',summary)
   projected=(project/'用户结果/04_论文/论文文件.md').read_text(encoding='utf-8')
   self.assertIn('未完成',projected)
   self.assertNotIn('](',projected)
   self.assertEqual(json.loads((project/'results.json').read_text())['results']['fixed-target']['total_cost'],22)
 def test_advanced_yaml_is_real_bound_demo_and_preserves_model(self):
  with tempfile.TemporaryDirectory() as folder:
   project=Path(folder);generated=demo.prepare(project)
   template=load_handoff(ROOT/'templates/modeling_handoff_advanced.yaml')
   self.assertEqual(template,generated)
   self.assertTrue(validate_handoff(template,project=project)['HANDOFF_READY'])
 def test_document_links_and_quickstart_agree(self):
  paths=[ROOT/'README.md',ROOT/'README_ZH.md',ROOT/'examples/sequential_inventory/README.md',ROOT/'docs/CHATGPT_WITH_QIMEN.md',*list((ROOT/'docs/beginner').glob('*.md')),*list((ROOT/'docs/advanced').glob('*.md')),*list((ROOT/'docs/developer').glob('*.md'))]
  for p in paths:
   for target in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8')):
    if '://' not in target and not target.startswith('#'):self.assertTrue((p.parent/target.split('#')[0]).exists(),(p,target))
  blocks=lambda p:re.findall(r'```powershell\n(.*?)```',p.read_text(encoding='utf-8'),re.S)
  first_run_blocks=blocks(ROOT/'docs/beginner/02_FIRST_RUN.md')
  self.assertEqual(len(first_run_blocks),1)
  self.assertEqual(len(first_run_blocks[0].strip().splitlines()),7)
  readme_en=(ROOT/'README.md').read_text(encoding='utf-8')
  readme_zh=(ROOT/'README_ZH.md').read_text(encoding='utf-8')
  self.assertIn('README_ZH.md',readme_en)
  self.assertIn('README.md',readme_zh)
  for doc in (readme_en,readme_zh):
   self.assertIn('docs/beginner/00_START_HERE.md',doc)
   self.assertIn('docs/beginner/02_FIRST_RUN.md',doc)
   self.assertIn('examples/sequential_inventory/run_demo.py',doc)
   self.assertIn('--prepare-only',doc)
   self.assertIn('--results-only',doc)
  self.assertLess(len((ROOT/'docs/beginner/00_START_HERE.md').read_text(encoding='utf-8')),1000)

 def test_success_projection_links_original_artifacts_without_copy(self):
  with tempfile.TemporaryDirectory() as folder:
   project=Path(folder);results=demo.run(project,artifacts=False)
   originals=['figures/inventory-cost.png','abstract.md','paper/final.docx','paper/main.pdf','supporting.zip']
   for n in originals:
    p=project/'artifacts'/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'link target only; not artifact acceptance')
   demo.write_beginner_summary(project,results,'passed')
   root=project/'用户结果'
   for p in root.rglob('*.md'):
    for target in re.findall(r'\]\(([^)]+)\)',p.read_text(encoding='utf-8')):self.assertTrue((p.parent/target).is_file(),(p,target))
   self.assertEqual([p for p in root.rglob('*') if p.suffix in {'.png','.docx','.pdf','.zip'}],[])
   self.assertIn('正式论文审阅未通过',(root/'04_论文/论文文件.md').read_text(encoding='utf-8'))
 def test_beginner_surface_uses_chinese_without_internal_jargon(self):
  paths=[ROOT/'docs/CHATGPT_WITH_QIMEN.md',ROOT/'examples/sequential_inventory/README.md',*list((ROOT/'docs/beginner').glob('*.md'))]
  for p in paths:
   text=p.read_text(encoding='utf-8')
   visible=re.sub(r'```.*?```','',text,flags=re.S)
   visible=re.sub(r'\]\([^)]*\)',']',visible)
   self.assertIsNone(re.search(r'HANDOFF|CONTRACT|GATE|MANIFEST|PROVENANCE|EVIDENCE_TRUST|FINAL_ACCEPTANCE|RECOVERY|RUNTIME|FIXTURE|Modeling Handoff|\bbaseline\b|\bcandidate\b',visible),p)
  self.assertEqual((ROOT/'templates/建模交接单.md').read_bytes(),(ROOT/'templates/modeling_handoff_beginner.md').read_bytes())

if __name__=='__main__':unittest.main()
