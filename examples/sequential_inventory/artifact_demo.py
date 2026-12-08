"""Real artifact smoke through QIMEN's existing publication components."""
from pathlib import Path
import json,zipfile
from cumcm_lab.paper_agent.official_figures import _publish
from cumcm_lab.paper_strategy.abstract_factsheet import build_abstract_fact_sheet,compose_abstract,check_abstract_against_fact_sheet
from cumcm_lab.paper_agent.package import write_docx,stage_final_package
from cumcm_lab.paper_agent.typeset_formal import write_cumcm_tex,compile_formal_pdf
from cumcm_lab.paper_agent.longform import assemble_longform
from cumcm_lab.paper_agent.review import review_paper

def build_artifacts(project,results):
 out=project/'artifacts';out.mkdir(exist_ok=False)
 values=[r['total_cost'] for r in results.values()]
 figure=_publish(out,figure_id='inventory-cost',template='model-comparison',data={'labels':list(results),'values':values,'xlabel':'Synthetic cost (cost units)'},purpose='Compare computed costs on a self-created announced-demand sequence.',claim_supported='Only these computed fixture costs are compared.',data_source='../results.json',experiment_status='EXECUTED_SYNTHETIC_FIXTURE',values=values,extra_caption_numbers={},units='cost units',limitations='Self-created demonstration; no inference to other demand sequences.')
 figure['path']=str(out/figure['path'])
 (out/'figures/figure-index.json').write_text(json.dumps({'figures':[figure]},indent=2),encoding='utf-8')
 sheet=build_abstract_fact_sheet(problem='a self-created inventory workflow demonstration',core_methods='bounded sequential actions and traceable announced-demand updates',questions={'Fixture':{'method':'fixed-target, demand-following and no-adaptation comparison','result':'costs 22, 10 and 22 cost units','result_source':'executed synthetic trace','status':'executed'}},key_innovations=[],key_metrics={'baseline':22,'candidate':10,'ablation':22},validated_strengths=['actions, transitions and data receipts checked'],limitations=['current demand is known before ordering','four periods only; not a research benchmark'],forbidden_claims=['universal superiority'],innovation_confirmed=False)
 abstract=compose_abstract(sheet);assert check_abstract_against_fact_sheet(abstract,sheet)['passed']
 (out/'abstract.md').write_text(abstract,encoding='utf-8');(out/'abstract-fact-sheet.json').write_text(json.dumps(sheet,indent=2),encoding='utf-8')
 # This is a minimal rendering fixture, not a reviewed long-form research paper.
 sections={k:'' for k in ['problem','analysis','assumptions','symbols','data','model','derivation','solve','experiment_design','results','figure_notes','sensitivity','robustness','advantages','limitations','improvements','conclusion','references','original_insight']}
 sections.update(abstract=abstract,problem='Self-created inventory fixture with announced current demand.',model='Stock next = max(0, stock + order - demand). Cost = order + 2*remaining stock + 10*unmet demand.',assumptions='Current demand is public before ordering. No future demand is used.',results='Fixed-target cost: 22. Demand-following cost: 10. No-adaptation cost: 22.',figure_notes='inventory-cost compares exact fixture costs in cost units.',limitations='Four synthetic periods. Not a competition result, research paper, or submission-ready artifact.',conclusion='The fixture exercises the downstream interfaces. It does not establish general policy performance.')
 markdown=assemble_longform(sections,figures=[figure],pack={'title':'QIMEN synthetic inventory artifact smoke'});(out/'paper').mkdir(exist_ok=True);md=out/'paper/candidate.md';md.write_text(markdown,encoding='utf-8')
 # Existing Review must reject promotion of this intentionally minimal smoke paper.
 review=review_paper(out,markdown=markdown,sections=sections,numbers={},insight={})
 assert not review['passed'] and any(x['code']=='PAPER_TOO_SHORT' for x in review['findings'])
 tex=write_cumcm_tex(out,sections,{},figures=[figure],title='QIMEN synthetic inventory artifact smoke')
 docx=write_docx(out,sections,md,figures=[figure],title='QIMEN synthetic inventory artifact smoke')
 pdf=compile_formal_pdf(out,tex)
 if pdf['status']!='SUCCESS' or pdf['TYPESETTING_FATAL_WARNINGS']:raise RuntimeError('PDF rendering failed; see typesetter-report.json')
 from docx import Document
 assert Document(docx['path']).paragraphs
 assert Path(pdf['path']).read_bytes().startswith(b'%PDF')
 with zipfile.ZipFile(out/'supporting.zip','w',zipfile.ZIP_DEFLATED) as z:
  for p in [project/'results.json',project/'handoff.json',out/'abstract.md',Path(docx['path']),Path(pdf['path'])]:z.write(p,p.name)
 with zipfile.ZipFile(out/'supporting.zip') as z:assert z.testzip() is None
 (out/'ARTIFACT_SMOKE.json').write_text(json.dumps({'ARTIFACT_SMOKE':'PASS','Figure':'PASS','Abstract':'PASS','DOCX':'PASS','PDF':'PASS','supporting':'PASS','Review_rejects_incomplete_paper':True,'submission_ready':False,'classification':'SYNTHETIC_RENDERING_SMOKE_NOT_SCIENTIFIC_DELIVERY'},indent=2),encoding='utf-8')
