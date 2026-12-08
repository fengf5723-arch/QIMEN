"""Self-created, deterministic inventory demonstration; not research evidence."""
from pathlib import Path
import argparse,csv,hashlib,json,shutil,sys
import yaml
from cumcm_lab.innovation_structure.modeling_handoff import execute_handoff,load_handoff,validate_handoff
from cumcm_lab.innovation_structure.sequential_handoff import canonical_json

def save(p,value):
 p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

class InventoryRuntime:
 def __init__(self,policy):self.policy=policy
 def initialize(self,data):self.demand=json.loads(data['demand']);self.i=0;return {'stock':0,'period':0}
 def next_action(self,state):
  if self.i==len(self.demand):return None
  # Current demand is announced before ordering; future demand is not used.
  target=self.demand[self.i] if self.policy=='demand-following' else 4
  return {'order':max(0,target-state['stock'])}
 def observe(self,action):return {'demand':self.demand[self.i],'arrived':action['order'],'consumed_binding_ids':['demand']}
 def update(self,state,action,o):self.i+=1;return {'stock':max(0,state['stock']+o['arrived']-o['demand']),'period':self.i}
 def cost(self,state,action,o,new):return action['order']+2*new['stock']+10*max(0,o['demand']-state['stock']-o['arrived'])
 def certificate(self,state,action,o,new):return new['stock']>=0 and new['period']==state['period']+1
 def terminated(self,state):return self.i==len(self.demand) and state['period']==len(self.demand)
 def close(self):pass

def prepare(project):
 project.mkdir(parents=True,exist_ok=True);data=project/'demand.json';code=project/'inventory-runtime.py'
 expected=[2,3,1,4]
 if data.exists() and json.loads(data.read_text())!=expected:raise ValueError('Existing input differs; use a new directory')
 save(data,expected)
 source_bytes=Path(__file__).read_text(encoding='utf-8').replace('\r\n','\n').encode('utf-8')
 if code.exists() and code.read_bytes()!=source_bytes:raise ValueError('Existing runtime differs; use a new directory')
 code.write_bytes(source_bytes)
 bindings=[dict(id=i,path=p.name,sha256=sha(p),role=role,provenance='SELF_CREATED_SYNTHETIC_DEMO') for i,p,role in [('demand',data,'data'),('implementation',code,'implementation')]]
 model={'provenance':'AI_SUPPLEMENT','raw_user_insights':[],'synthetic':True,'state':'nonnegative stock and period','information':'current demand announced before order; future demand unused','action':'integer order between zero and four','transition':'stock_next=max(0,stock+order-demand)','cost':'order + 2*stock_next + 10*unmet_demand','termination':'all four supplied periods processed','baseline':'order up to four','candidate':'order up to announced current demand','ablation':'replace candidate target by fixed target four'}
 descriptions={'state':model['state'],'observation':'arrived order and realized announced demand','action':model['action'],'exogenous_input':model['information'],'update':model['transition'],'constraints':'nonnegative stock; bounded orders','objective':model['cost'],'termination':model['termination'],'certificate':'stock and period transition check','data_binding':'hash-checked demand bytes drive observations, actions and costs'}
 process={k:{'description':v,'binding_ids':['implementation','demand']} for k,v in descriptions.items()};process.update(max_steps=5,action_constraints=[dict(kind='interval',field='order',lower=0,upper=4)],measurement_adapters=[])
 handoff=dict(schema_version='2.0',kind='SEQUENTIAL_DECISION_PROCESS',purpose='TEST_FIXTURE',source_document=model,source_document_sha256=hashlib.sha256(canonical_json(model).encode()).hexdigest(),provenance=dict(origin='AI_SUPPLEMENT',source='Self-created public inventory demonstration',original_sha256=hashlib.sha256(canonical_json(model).encode()).hexdigest(),normalization_diff='identity'),bindings=bindings,process=process)
 save(project/'handoff.json',handoff);(project/'handoff.yaml').write_text(yaml.safe_dump(handoff,allow_unicode=True,sort_keys=False),encoding='utf-8',newline='\n')
 assert load_handoff(project/'handoff.yaml')==load_handoff(project/'handoff.json');return handoff

def write_beginner_summary(project, results, artifact_status='not-run'):
 # Presentation only: use executed results; do not promote scientific status.
 baseline=results['fixed-target']['total_cost'];candidate=results['demand-following']['total_cost']
 complete=all(r.get('MODEL_EXECUTABLE') is True and r.get('status')=='completed' for r in results.values())
 consumed=all(r.get('DATA_CONSUMED_BY_MODEL') is True for r in results.values())
 lines=['# 先看这里：仓库补货 Demo', '',
        ('✅ 模型检查与三组实验完成。' if complete else '❌ 实验未全部完成，请查看技术详情。'),
        ('✅ 数据连接：四天需求已被模型实际使用。' if consumed else '⚠️ 数据使用尚未全部确认。'), '',
        f'简单对照总费用：{baseline:g}；按当天需求补货：{candidate:g}；少花：{baseline-candidate:g}（费用单位）。',
        f"移除按需调整后，总费用为 {results['no-adaptation']['total_cost']:g}。这就是本例的消融对比。", '',
        '这些数字只描述这四天的自建数据。当天需求事先已知；不能据此断言其他需求下也更好。',
        '⚠️ 稳健性检查：本 Demo 未执行需求扰动或其他场景实验。',
        '⚠️ 结果可信度：已检查动作、步骤和数据使用；不代表正式论文的完整可信度审查通过。', '']
 if artifact_status=='passed':
  lines += ['✅ 图表、摘要、Word/PDF 示例文档和支撑包已生成。',
            '⚠️ 正式论文审阅未通过：这是刻意保留的短示例稿，不能用于投稿或参赛提交。', '',
            '## 看图和文档', '', '[对比图](artifacts/figures/inventory-cost.png) · [摘要](artifacts/abstract.md) · [Word 示例](artifacts/paper/final.docx) · [PDF 示例](artifacts/paper/main.pdf) · [支撑包](artifacts/supporting.zip)', '']
 elif artifact_status=='failed':
  lines += ['❌ 图表或文档生成未完成。上面的实验结果仍可读取；请保留错误信息并查看产物日志。', '缺少 TeX 时先使用只跑结果的入口，不要把失败的文档步骤标成成功。', '']
 else:
  lines += ['💡 图表和论文示例：本次未运行。需要时按「生成论文示例」指引，换一个新项目目录运行。', '']
 lines += ['## 下一步', '', '打开新手指南的「准备自己的模型」，复制中文建模交接单，与 ChatGPT 整理已经确定的模型。', '',
           '<details><summary>查看技术详情</summary>', '',
           '[结果记录](results.json) · [建模交接单](handoff.json)', '',
           '[对照运行](modeling-handoff/fixed-target/RESULT.json) · [方案运行](modeling-handoff/demand-following/RESULT.json) · [消融运行](modeling-handoff/no-adaptation/RESULT.json)', '',
           '各运行目录的 trace.jsonl 保存逐步轨迹和数据使用记录。所有原有机器字段均保留。', '', '</details>', '']
 (project/'summary.md').write_text('\n'.join(lines),encoding='utf-8')
 write_chinese_outputs(project,results,artifact_status)

def write_chinese_outputs(project, results, artifact_status):
 # User-facing projection only. Keep original machine files and large artifacts in place.
 root=project/'用户结果'
 sections=['00_开始这里','01_题目与模型','02_实验结果','03_图表','04_论文','05_支撑材料','06_检查报告']
 for name in sections:(root/name).mkdir(parents=True,exist_ok=True)
 def write(name,text):
  (root/name).write_text(text+'\n',encoding='utf-8')
 summary=(project/'summary.md').read_text(encoding='utf-8').split('<details>')[0]
 # Links in the legacy summary are relative to the project; the projection is two levels deeper.
 summary=summary.replace('](artifacts/','](../../artifacts/')
 write('02_实验结果/结果摘要.md',summary)
 write('00_开始这里/开始这里.md','# 仓库补货示例\n\n先看[结果摘要](../02_实验结果/结果摘要.md)，再看[模型说明](../01_题目与模型/模型说明.md)。\n\n[图表](../03_图表/图表索引.md) · [论文文件](../04_论文/论文文件.md) · [支撑材料](../05_支撑材料/支撑材料.md) · [最终检查](../06_检查报告/最终报告.md)\n\n这是自建数据的教学例子，不是正式参赛论文。')
 write('01_题目与模型/模型说明.md','# 模型说明\n\n四天需求依次为 2、3、1、4。当天需求在补货前已知，初始库存为零，每次补货为 0 至 4 的整数。\n\n下一天库存 = max(0, 当前库存 + 补货量 - 当天需求)。每天费用 = 补货量 + 2 × 剩余库存 + 10 × 未满足需求。四天后结束。\n\n对照方案：把库存补到 4。改进方案：补足当天所需数量。消融对比：移除按需调整，恢复固定目标 4。\n\n模型与数据完全自建，未使用用户原创内容；没有验证其他需求场景。')
 write('01_题目与模型/建模交接单.md','# 建模交接单（已填示例）\n\n题目：四天仓库补货。\n核心想法：在当天需求已知时，比较固定目标补货和按需补货。\n对象：仓库、货物、当天需求。\n状态：库存、天数。\n我能控制什么：补货量。\n变化、限制与目标：见[模型说明](模型说明.md)。\n数据：自建的四天需求 2、3、1、4。\n对照方法：库存补到 4。\n改进：根据当天需求补货。\n不确定：未知需求及其他条件下的表现尚未验证。\n来源：AI 补充的教学例子，没有用户原创思想。')
 with (root/'02_实验结果/实验结果.csv').open('w',encoding='utf-8-sig',newline='') as f:
  writer=csv.writer(f);writer.writerow(['方案','总费用','范围'])
  for label,key in [('对照方案','fixed-target'),('改进方案','demand-following'),('消融对比','no-adaptation')]:
   cost=results[key]['total_cost'];writer.writerow([label,cost,'四天自建数据，当天需求事先已知'])
   folder=root/'02_实验结果'/label;folder.mkdir(exist_ok=True)
   (folder/'结果说明.md').write_text(f'# {label}\n\n本次总费用：{cost:g}。只适用于本例四天数据。\n\n[查看汇总](../结果摘要.md) · [技术详情](../../06_检查报告/技术详情.md)\n',encoding='utf-8')
 for label,message in [('稳健性检查','未执行其他需求条件下的实验，不能标为通过。'),('失效情况','未做系统失效场景分析。已知限制：需求在当天补货前可知，不能推广到未知需求。')]:
  folder=root/'02_实验结果'/label;folder.mkdir(exist_ok=True);(folder/'检查说明.md').write_text('# '+label+'\n\n'+message+'\n',encoding='utf-8')
 if artifact_status=='passed':
  write('03_图表/图表索引.md','# 图表\n\n[费用对比图](../../artifacts/figures/inventory-cost.png)')
  write('04_论文/论文文件.md','# 论文示例\n\n[摘要](../../artifacts/abstract.md) · [论文（Word）](../../artifacts/paper/final.docx) · [论文（PDF）](../../artifacts/paper/main.pdf)\n\n这是短示例稿，正式论文审阅未通过，不能直接提交。')
  write('05_支撑材料/支撑材料.md','# 支撑材料\n\n[打开支撑材料压缩包](../../artifacts/supporting.zip)\n\n图表、论文和压缩包各保留一份，通过索引打开，不重复保存。')
 else:
  state='未运行' if artifact_status=='not-run' else '未完成，请保留报错并检查文档环境'
  for name,title in [('03_图表/图表索引.md','图表'),('04_论文/论文文件.md','论文'),('05_支撑材料/支撑材料.md','支撑材料')]:write(name,'# '+title+'\n\n本次文档步骤'+state+'。没有将部分产物标为成功。')
 write('06_检查报告/最终报告.md','# 最终检查\n\n实验状态和限制见[结果摘要](../02_实验结果/结果摘要.md)。\n\n稳健性检查与系统失效分析尚未执行。文档步骤：'+{'not-run':'未运行','passed':'已生成短示例，正式论文审阅未通过','failed':'未完成'}[artifact_status]+'。\n\n[查看技术详情](技术详情.md)')
 write('06_检查报告/技术详情.md','# 技术详情\n\n内部机器字段与原文件名保持不变。中文目录仅为展示层，不改变任何检查结果。\n\n[结果记录](../../results.json) · [正式交接文件](../../handoff.json)\n\n'+ ' · '.join(f'[{label}](../../modeling-handoff/{key}/RESULT.json)' for label,key in [('对照方案','fixed-target'),('改进方案','demand-following'),('消融对比','no-adaptation')]))

def run(project,artifacts=True):
 h=prepare(project);assert validate_handoff(h,project=project)['HANDOFF_READY'];results={}
 for policy in ['fixed-target','demand-following','no-adaptation']:
  r=execute_handoff(h,project=project,run_id=policy,runtime=InventoryRuntime(policy));assert r['MODEL_EXECUTABLE'] and r['DATA_CONSUMED_BY_MODEL'];results[policy]=r
 assert results['fixed-target']['total_cost']==22 and results['demand-following']['total_cost']==10 and results['no-adaptation']['total_cost']==22
 save(project/'results.json',{'synthetic':True,'scope':'four announced-demand periods; not an empirical benchmark','results':results})
 write_beginner_summary(project,results)
 if artifacts:
  try:
   from artifact_demo import build_artifacts
   build_artifacts(project,results)
  except Exception:
   write_beginner_summary(project,results,'failed')
   raise
  write_beginner_summary(project,results,'passed')
 return results

def main():
 if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf-8')
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--project',type=Path,required=True);ap.add_argument('--prepare-only',action='store_true',help='仅准备示例数据和建模交接单');ap.add_argument('--results-only',action='store_true',help='只跑实验并生成中文摘要，不需要 TeX');a=ap.parse_args()
 if a.prepare_only:prepare(a.project.resolve());print('示例模型与数据已准备好，可以继续检查模型。');return
 results=run(a.project.resolve(),artifacts=not a.results_only);print('先看结果摘要：'+str(a.project.resolve()/'用户结果/02_实验结果/结果摘要.md'));print(json.dumps({k:v['total_cost'] for k,v in results.items()}));
 if not a.results_only:print('图表、论文与检查报告：'+str(a.project.resolve()/'用户结果'))
if __name__=='__main__':main()
