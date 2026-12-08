"""Rebuild two teaching figures from retained V1 evidence and visual candidates.

Requires existing V1 outputs and host-generated assets; does not call an image
model or rerun scientific experiments. Review observations stay pending.
"""
from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from cumcm_lab.figures.figure_candidates import import_candidates, select_candidate, fingerprint
from cumcm_lab.figures.figure_workflow import read_json, write_json
from cumcm_lab.figures.editable_svg import build, tag
from cumcm_lab.figures.figure_review import review
from cumcm_lab.figures.spec import sha256_file


def region(key, box, members, role):
    return {"id": key, "box": box, "members": members, "heading_key": key, "role": role}


def layouts(kind):
    if kind == "overview":
        return [
            {"width":1000,"height":620,
             "elements":{"idea":[40,205,210,85], "formal":[40,390,210,100],
                         "proof":[325,210,280,100], "experiment":[325,380,280,125],
                         "claim":[685,210,270,115], "condition":[685,355,270,170]},
             "relations":{"deduce":{"via":[[282,440],[282,260]]},
                          "numerical":{"via":[[645,442],[645,285]]}},
             "regions":[region("setup",[25,120,240,420],["idea","formal"],"secondary"),
                        region("checks",[300,120,330,420],["proof","experiment"],"primary"),
                        region("outcome",[665,120,310,420],["claim","condition"],"feasible")]},
            {"width":900,"height":820,
             "elements":{"idea":[180,165,210,90], "formal":[465,165,250,90],
                         "proof":[50,375,330,120], "experiment":[480,375,360,120],
                         "claim":[175,620,220,100], "condition":[410,610,310,135]},
             "relations":{"deduce":{"via":[[590,305],[215,305]]},
                          "logical":{"via":[[215,545],[285,545]]},
                          "numerical":{"via":[[660,550],[285,550]]}},
             "regions":[region("setup",[155,110,590,180],["idea","formal"],"secondary"),
                        region("checks",[25,320,850,200],["proof","experiment"],"primary"),
                        region("outcome",[155,565,590,190],["claim","condition"],"feasible")]}
        ]
    return [
        {"width":1000,"height":650,"elements":{"region":[40,170,580,395],"certificate":[685,265,270,175]},
         "relations":{},"regions":[region("geometry",[25,120,610,465],["region"],"primary"),
                                  region("certificate",[665,120,310,465],["certificate"],"feasible")]},
        {"width":850,"height":900,"elements":{"region":[100,155,650,425],"certificate":[195,670,460,140]},
         "relations":{},"regions":[region("geometry",[75,110,700,485],["region"],"primary"),
                                  region("certificate",[160,625,530,205],["certificate"],"feasible")]}
    ]


def records_for(kind, asset_manifest, folder):
    result = []
    for i, layout in enumerate(layouts(kind)):
        cid = ("horizontal" if i == 0 else "vertical") + "-" + kind
        record = {"schema_version":2,"candidate_id":cid,
            "description":("三段分区、左右阅读、条件区间放在结论旁" if i == 0 else "自上而下、并列检验、下方汇合") if kind=="overview"
                          else ("左侧等比例几何、右侧独立上界证书" if i == 0 else "上方几何、下方上界证书"),
            "axis":"left-to-right" if i == 0 else "top-to-bottom",
            "reading_order":list(layout["elements"]),
            "module_regions":[{"id":r["id"],"members":r["members"]} for r in layout["regions"]],
            "visual_focus":"条件成立范围与检验分工" if kind=="overview" else "精确可行域与达到上界的顶点",
            "suitable_for":["方法总览","双栏论文"] if kind=="overview" else ["数学结构","精确优化几何"],
            "borrow":["分区占比","阅读顺序","结论视觉层级"],
            "untrusted":["图片中的公式、数值、关系和全部文字不作为事实输入；由绑定源内容重建"],
            "recommendation":"preferred" if i == 0 else "alternative",
            "layout":layout}
        if kind == "overview":
            asset = asset_manifest["assets"][i]
            name = f"candidate-{i+1}.png"
            shutil.copyfile(asset["path"],folder/name)
            record["image"]={"path":name,"sha256":sha256_file(folder/name)}
            record["origin"]={k:v for k,v in asset.items() if k != "path"}
            record["inspection"]={"reviewer":"Codex host, actual generated image inspected",
                "observations":"图A为左设问/中间两路/右结论区间；图B为上设问/中间两列/底部结论。保留分区和阅读顺序，重建全部文字与箭头；不继承图片里的经验现象作为充要条件证明。"}
        else:
            record["origin"]={"kind":"authored-description","source":"源三角形数学定义的两种宿主构图；无 Image 调用"}
        result.append(record)
    return result


def selection(intent, records, out, reason):
    write_json(out/"candidate-input.json",{"schema_version":2,"figure_id":read_json(intent)["figure_id"],"candidates":records})
    catalog = import_candidates(intent,out/"candidate-input.json",out/"imported")
    chosen = catalog["candidates"][0]["candidate_id"]
    decision = {"schema_version":2,"reviewer":"Codex host","selected_id":chosen,"reason":reason,
        "comparison":[{"candidate_id":r["candidate_id"],"candidate_sha256":fingerprint(r),
                      "strengths":(("设问/并列检验/结论三列；条件区间与结论相邻" if i==0 else "上下对称，中间双检验、底部结论带醒目")
                                   if "overview" in r["candidate_id"] else
                                   ("几何主体与已有上界论证并排，可直接对照" if i==0 else "几何置顶且居中，适合竖向讲解")),
                      "tradeoffs":(("需把图片长段落重建为中文源标签；小区间须检查标注拥挤" if i==0 else "纵向占高更多；分支路由更长，压缩后不利于本例纸面")
                                   if "overview" in r["candidate_id"] else
                                   ("右侧证书增加宽度需求" if i==0 else "上下分离使几何与证书对照距离更远")),
                      "conclusion":"采用：纸面横向效率较好" if i==0 else "保留对照：纵向占高更多"}
                     for i,r in enumerate(catalog["candidates"])],
        "rejected":[{"candidate_id":r["candidate_id"],"reason":"纵向占据更高论文版面；本例横向布局更紧凑且保留检验并列/数学主体"}
                    for r in catalog["candidates"][1:]]}
    write_json(out/"decision.json",decision)
    select_candidate(intent,out/"imported/candidates.json",out/"decision.json",out/"selected")
    build(intent,out/"selected/concept.json",out/"build")
    return review(intent,out/"build")


def edit_evidence(before: Path, after: Path, kind: str) -> dict:
    a,b=ET.parse(before/"figure.svg"),ET.parse(after/"figure.svg")
    def element(tree,key):
        return next(e for e in tree.iter() if e.get("id")==key)
    key="formal" if kind=="overview" else "certificate"
    result={"label_changed":"".join(element(a,"label-"+key).itertext()) != "".join(element(b,"label-"+key).itertext()),
            "module_moved":element(a,"shape-"+key).get("y") != element(b,"shape-"+key).get("y"),
            "has_editable_text":bool(b.findall(".//"+tag("text"))),
            "raster_count":len(b.findall(".//"+tag("image")))}
    if kind=="overview":
        result["arrow_changed"]=element(a,"arrow-deduce").get("d") != element(b,"arrow-deduce").get("d")
        result["relations_unchanged"]=read_json(before/"science.json")["relations"] == read_json(after/"science.json")["relations"]
        result["computation_unchanged"]=read_json(before/"science.json")["computation"] == read_json(after/"science.json")["computation"]
    else:
        result["geometry_unchanged"]=read_json(before/"science.json")["objects"]["region"] == read_json(after/"science.json")["objects"]["region"]
    return result


def run(baseline: Path, assets: Path, output: Path) -> int:
    output.mkdir(parents=True,exist_ok=False)
    asset_manifest=read_json(assets)
    summaries=[]
    for name,kind in (("A-overview","overview"),("B-mathematical","mathematical")):
        folder=output/name
        folder.mkdir()
        science=read_json(baseline/name/"final/science.json")
        intent=read_json(baseline/name/"final/intent.json")
        if kind=="overview":
            science["section_titles"]={"setup":"01 问题与形式化","checks":"02 数学与运行核对","outcome":"03 有条件的命题"}
            for primitive in science["objects"]["condition"]["primitives"]:
                if primitive["kind"]=="circle":
                    primitive["open_endpoint"]=True
        else:
            science["section_titles"]={"geometry":"01 精确可行域","certificate":"02 上界与达到"}
            science["objects"]["certificate"]={"kind":"node","label":"最优性证书\nx + 2y ≤ 2(x + y)\n≤ 2\n(0, 1) 取等号",
                "provenance":"原 V1 footer 的解析上界与达到点；无新增求解或实验结果","role":"feasible"}
            intent["required_objects"].append("certificate")
            intent["layout_hints"]["layers"].append(["certificate"])
        write_json(folder/"science.json",science)
        intent["science_source"]={"path":"science.json","sha256":sha256_file(folder/"science.json")}
        write_json(folder/"intent.json",intent)
        records=records_for(kind,asset_manifest,folder)
        first=selection(folder/"intent.json",records,folder,"依据实际候选选择横向分区；减少底部独立区间的留白，保留证明/数值的角色区别。" if kind=="overview" else "将精确几何与原文已有的上界证书并排，数学坐标完整保留。")
        revised=folder/"revision-1"
        revised.mkdir()
        edited_science=copy.deepcopy(science)
        edited_records=copy.deepcopy(records)
        if kind=="overview":
            edited_science["objects"]["formal"]["label"]="写成递推式\nxₖ₊₁ = (1−2α)xₖ"
            edited_records[0]["layout"]["elements"]["formal"][1]=365
            edited_records[0]["layout"]["relations"]["deduce"]={"via":[[282,415],[282,260]]}
            for r in edited_records:
                shutil.copyfile(folder/r["image"]["path"],revised/r["image"]["path"])
        else:
            edited_science["objects"]["certificate"]["label"]="可核验的上界\nx + 2y ≤ 2(x + y)\n≤ 2\n(0, 1) 取等号"
            edited_records[0]["layout"]["elements"]["certificate"][1]=245
        write_json(revised/"science.json",edited_science)
        edited_intent=copy.deepcopy(intent)
        edited_intent["science_source"]["sha256"]=sha256_file(revised/"science.json")
        write_json(revised/"intent.json",edited_intent)
        second=selection(revised/"intent.json",edited_records,revised,"局部修订：标签表达更直接；模块上移；主案例重算分支箭头路径。数学关系和计算快照保持不变。")
        edits=edit_evidence(folder/"build",revised/"build",kind)
        write_json(folder/"edit-verification.json",edits)
        final_report = second
        if kind == "overview":
            # Second revision follows the actual page inspection: separate axis
            # labels and enlarge the open endpoint symbols, without changing 0/1.
            final_dir=folder/"revision-2"
            final_dir.mkdir()
            final_science=copy.deepcopy(edited_science)
            geometry=final_science["objects"]["condition"]
            geometry["domain"]=[-.15,1.35,-.30,.35]
            for primitive in geometry["primitives"]:
                if primitive["id"]=="valid": primitive["label_at"]=[.5,.22]
                if primitive["id"] in {"left","right"}:
                    primitive["label_at"][1]=-.23
                    primitive["radius"]=.035
                if primitive["id"]=="alpha": primitive["label_at"]=[1.26,-.055]
            for record in edited_records:
                shutil.copyfile(folder/record["image"]["path"],final_dir/record["image"]["path"])
            write_json(final_dir/"science.json",final_science)
            final_intent=copy.deepcopy(edited_intent)
            final_intent["science_source"]["sha256"]=sha256_file(final_dir/"science.json")
            write_json(final_dir/"intent.json",final_intent)
            final_report=selection(final_dir/"intent.json",edited_records,final_dir,
                "真实页尺度审图发现0/1挤在轴线上；仅增大标注间距和空心端点符号，保持区间端点、递推、数据和关系不变。")
            write_json(folder/"revision-2-notes.json",{
                "trigger":"Host inspected revision-1 preview.png and page.png",
                "problem":"0/1 labels touch the interval line at paper size",
                "change":"display domain, label offsets, symbolic endpoint radius only",
                "science_invariants":["interval endpoints 0 and 1","strict inequalities","relations","trajectories"],
                "final_automated_passed":final_report["automated_passed"],
                "findings":final_report["findings"]})
        summaries.append({"case":name,"final_passed":final_report["automated_passed"],
                          "final_path":"revision-2/build" if kind=="overview" else "revision-1/build",
                          "initial_passed":first["automated_passed"],"revised_passed":second["automated_passed"],
                          "findings":first["findings"],"revision_findings":second["findings"],"edits":edits,
                          "visual_review":"PENDING_RENDERED_INSPECTION"})
    write_json(output/"summary.json",summaries)
    print(json.dumps(summaries,ensure_ascii=False,indent=2))
    return 0 if all(r["initial_passed"] and r["revised_passed"] and r["final_passed"] for r in summaries) else 1


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline",type=Path,required=True)
    parser.add_argument("--assets",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    raise SystemExit(run(args.baseline,args.assets,args.output))
