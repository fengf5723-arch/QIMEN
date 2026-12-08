"""Three reproducible local demonstrations, not formal competition experiments.

Usage: python examples/figure-workflow/run_examples.py --output <task directory>
No model, network, simulation campaign or solver service is called.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from cumcm_lab.figures.editable_svg import build
from cumcm_lab.figures.figure_review import review
from cumcm_lab.figures.figure_workflow import prepare, write_json
from cumcm_lab.figures.spec import sha256_file


def node(label, provenance, role="primary"):
    return {"kind": "node", "label": label, "provenance": provenance, "role": role}


def case_sources():
    overview = {
        "title": "让反例把宽泛猜想变成有条件的命题",
        "subtitle": "示例：对 f(x)=x²，固定正步长的梯度下降是否一定收敛？",
        "footer": "思考的推进：从“任意正步长”收缩为“0 < α < 1”；数值现象与证明分开记录。",
        "caption": "图 A  猜想修正的研究过程。对 f(x)=x²，实际执行的两组更新分别表现为收缩和发散；递推式进一步给出非零初值收敛到0的充要条件 0<α<1。下方空心端点表示严格不等式。此为工作流教学示例，不归因于作者的新研究发现。",
        "objects": {
            "idea": node("初始猜想\n正步长总能收敛？", "本轮用户任务：作者提出思路，系统验证推演", "secondary"),
            "formal": node("形式化\nxₖ₊₁ = (1−2α)xₖ", "研究工作流定义：先给猜想明确的数学含义"),
            "proof": node("数学推演\n收缩条件\n|1−2α|<1", "逻辑论证与反例各自决定命题的成立范围"),
            "experiment": node("运行核对\nα=0.25 收缩\nα=1.25 发散", "真实执行数值实验，不能替代严格证明"),
            "claim": node("修正后的命题\n非零初值趋于0\n0<α<1", "用户保留科学采用判断；结果按证据强度表述", "feasible"),
        },
        "relations": {
            "formalize": {"source": "idea", "target": "formal"},
            "deduce": {"source": "formal", "target": "proof"},
            "test": {"source": "formal", "target": "experiment"},
            "logical": {"source": "proof", "target": "claim"},
            "numerical": {"source": "experiment", "target": "claim"},
        },
    }
    overview["objects"]["condition"] = {
        "kind":"geometry", "label":"步长的成立区间", "domain":[-.1,1.3,-.12,.16],
        "provenance":"由 |1-2α|<1 等价推得 0<α<1；端点 α=0 或1 对非零初值不收敛到0",
        "primitives":[
            {"id":"range", "kind":"line", "start":[-.03,0], "end":[1.2,0], "role":"neutral_mid"},
            {"id":"valid", "kind":"line", "start":[0,0], "end":[1,0], "role":"feasible", "label":"收敛区间：0 < α < 1", "label_at":[.5,.09]},
            {"id":"left", "kind":"circle", "center":[0,0], "radius":.016, "role":"feasible", "label":"0", "label_at":[0,-.08]},
            {"id":"right", "kind":"circle", "center":[1,0], "radius":.016, "role":"feasible", "label":"1", "label_at":[1,-.08]},
            {"id":"alpha", "kind":"label", "label":"α", "label_at":[1.26,-.01]},
        ]}
    overview["relations"]["condition"] = {"source":"claim", "target":"condition"}
    trajectories = {}
    for alpha in (.25, 1.25):
        value = 1.0
        values = [value]
        for _ in range(4):
            value -= alpha * 2 * value
            values.append(value)
        trajectories[str(alpha)] = values
    overview["computation"] = {"trajectories":trajectories, "code_sha256":sha256_file(Path(__file__))}
    geometry = {
        "title": "把约束、可行域与最优顶点画在同一个坐标系",
        "subtitle": "精确定义：x ≥ 0，y ≥ 0，x + y ≤ 1；目标为最大化 x + 2y",
        "footer": "由 x + 2y ≤ 2(x + y) ≤ 2，且 (0, 1) 取等号，最优值为 2。",
        "caption": "图 B  三角形可行域与最优顶点。多边形顶点和约束直线由精确坐标生成，x、y 使用同一比例尺。目标上界通过不等式直接验证；绘图没有运行或替代正式求解实验。",
        "objects": {"region": {"kind": "geometry", "label": "线性约束的几何结构", "domain": [-.25, 1.35, -.23, 1.30],
            "provenance": "精确定义 D={(x,y):x>=0,y>=0,x+y<=1}；独立不等式 x+2y<=2",
            "primitives": [
                {"id":"feasible", "kind":"polygon", "points":[[0,0],[1,0],[0,1]], "label":"可行域 D", "label_at":[.28,.3]},
                {"id":"xaxis", "kind":"line", "start":[-.12,0], "end":[1.2,0], "role":"neutral_mid", "label":"x", "label_at":[1.26,-.01]},
                {"id":"yaxis", "kind":"line", "start":[0,-.10], "end":[0,1.15], "role":"neutral_mid", "label":"y", "label_at":[-.04,1.24]},
                {"id":"boundary", "kind":"line", "start":[0,1], "end":[1,0], "role":"secondary", "label":"x + y = 1", "label_at":[.8,.57]},
                {"id":"origin", "kind":"point", "at":[0,0], "label":"(0, 0)", "label_at":[-.09,-.13]},
                {"id":"right", "kind":"point", "at":[1,0], "label":"(1, 0)", "label_at":[1,-.13]},
                {"id":"optimal", "kind":"point", "at":[0,1], "role":"feasible", "label":"(0, 1)：最优解", "label_at":[.4,1.06]},
            ]}},
        "relations": {},
    }
    # A small REAL deterministic computation, verified independently below.
    x = 8.0
    samples = [{"iteration": 0, "x": x, "objective": (x - 3) ** 2}]
    for iteration in range(1, 13):
        x -= .2 * (2 * (x - 3))
        samples.append({"iteration": iteration, "x": x, "objective": (x - 3) ** 2})
    max_error = max(abs(row["x"] - (3 + 5 * .6 ** row["iteration"])) for row in samples)
    assert max_error < 1e-12
    composite = {
        "title": "更新机制与实际运行结果相互对应",
        "subtitle": "确定性教学算例：f(x) = (x − 3)²，初值 x₀ = 8，步长 α = 0.2",
        "footer": "每一步误差满足 eₖ₊₁ = 0.6 eₖ；右侧曲线来自实际执行的 12 次更新。",
        "caption": "图 C  梯度下降的机制与运行结果。左侧明确梯度和更新关系，右侧使用本脚本真实计算的目标值。闭式解 xₖ=3+5×0.6ᵏ 独立复核所有迭代值。该算例用于工作流验收，不是比赛实验或方法优越性证据。",
        "objects": {
            "initial": node("初始状态\nx₀ = 8", "算例明确给定初值", "secondary"),
            "gradient": node("计算梯度\ngₖ = 2(xₖ − 3)", "f(x)=(x-3)^2 的解析导数"),
            "update": node("执行更新\nxₖ₊₁ = xₖ − 0.2gₖ", "本脚本实际执行 12 次确定性更新", "feasible"),
            "objective": {"kind":"plot", "label":"实际计算的目标值", "template":"convergence",
                "provenance":"run_examples.py 的 samples；与闭式解独立比对，最大误差 < 1e-12",
                "data": {"iteration":[r["iteration"] for r in samples], "objective":[r["objective"] for r in samples],
                         "xlabel":"迭代次数 k", "ylabel":"目标值 f(xₖ)", "proposed_label":"真实运行结果"}},
        },
        "relations": {
            "differentiate":{"source":"initial", "target":"gradient"},
            "step":{"source":"gradient", "target":"update"},
            "record":{"source":"update", "target":"objective"},
        },
        "computation": {"samples":samples, "max_error_against_closed_form":max_error,
                        "code_sha256":sha256_file(Path(__file__))},
    }
    return [("A-overview", "overview", overview, [["idea"],["formal"],["proof","experiment"],["claim"],["condition"]]),
            ("B-mathematical", "mathematical", geometry, [["region"]]),
            ("C-composite", "composite", composite, [["initial"],["gradient"],["update"],["objective"]])]


def run(output: Path):
    output.mkdir(parents=True, exist_ok=False)
    summaries = []
    for name, kind, science, layers in case_sources():
        folder = output / name
        folder.mkdir()
        write_json(folder / "science.json", science)
        intent = {"schema_version":1, "figure_id":name, "figure_type":kind,
                  "message":science["title"], "reader_task":science["subtitle"],
                  "original_idea":"教学与流程验收示例，不归因于作者的新研究发现",
                  "required_objects":list(science["objects"]), "required_relations":list(science["relations"]),
                  "do_not_omit":list(science["objects"]), "layout_hints":{"layers":layers},
                  "page_target":{"width_mm":180, "minimum_text_pt":7},
                  "acceptance":["源内容一致", "关系完整", "具名可编辑", "论文尺寸可读"],
                  "science_source":{"path":"science.json", "sha256":sha256_file(folder / "science.json")}}
        write_json(folder / "intent.json", intent)
        reference_path = None
        if kind == "overview":
            reference_path = folder / "reference.json"
            write_json(reference_path, {"description":"居中的双分支结构，数学与实验分别汇入结论；不提供科学文字或关系", "borrow":["分区", "阅读方向"],
                                        "source":"本任务的人工构图说明；未调用图像模型"})
        concepts = prepare(folder / "intent.json", folder, reference_path)
        selected = concepts[0]
        if kind == "overview":
            selected["height"] = 750
            selected["elements"] = {
                "idea":[35,220,192,100], "formal":[270,220,210,100],
                "proof":[520,130,220,100], "experiment":[520,320,220,112],
                "claim":[780,220,190,100], "condition":[165,480,680,200]}
            selected["relations"]["condition"] = {"via":[[875,460],[505,460]]}
        if kind == "mathematical":
            selected["height"] = 660
            selected["elements"]["region"] = [100,110,800,475]
        write_json(folder / "selected-concept.json", selected)
        build(folder / "intent.json", folder / "selected-concept.json", folder / "final")
        report = review(folder / "intent.json", folder / "final")
        # An actual source/placement edit, rebuilt into a separate revision directory.
        revised_science = copy.deepcopy(science)
        revised_concept = copy.deepcopy(selected)
        edited_id = next(iter(science["objects"]))
        if kind == "overview":
            revised_science["objects"][edited_id]["label"] = "待验证的猜想\n正步长总能收敛？"
            revised_concept["elements"][edited_id][1] += 16
            revised_concept["relations"]["formalize"] = {"via":[[248,292]]}
        elif kind == "mathematical":
            revised_science["objects"][edited_id]["primitives"][0]["label"] = "约束可行域 D"
            revised_concept["elements"][edited_id][0] += 10
        else:
            revised_science["objects"][edited_id]["label"] = "初始点\nx₀ = 8"
            revised_concept["elements"][edited_id][0] += 12
            revised_concept["relations"]["differentiate"] = {"via":[[188,212]]}
        write_json(folder / "science-edited.json", revised_science)
        revised_intent = copy.deepcopy(intent)
        revised_intent["science_source"] = {"path":"science-edited.json", "sha256":sha256_file(folder / "science-edited.json")}
        write_json(folder / "intent-edited.json", revised_intent)
        write_json(folder / "concept-edited.json", revised_concept)
        build(folder / "intent-edited.json", folder / "concept-edited.json", folder / "edited")
        edited_report = review(folder / "intent-edited.json", folder / "edited")
        summaries.append({"case":name, "automated_passed":report["automated_passed"],
                          "edited_passed":edited_report["automated_passed"],
                          "findings":report["findings"], "edited_findings":edited_report["findings"],
                          "actual_edit":{"label_changed":True, "module_moved":True,
                                         "arrow_waypoint_changed":kind != "mathematical"},
                          "visual_review":"PENDING_RENDERED_INSPECTION"})
    write_json(output / "summary.json", summaries)
    print(json.dumps(summaries, ensure_ascii=False, indent=2))
    return 0 if all(r["automated_passed"] and r["edited_passed"] for r in summaries) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    raise SystemExit(run(parser.parse_args().output))
