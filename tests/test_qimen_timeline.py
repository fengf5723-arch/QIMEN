import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from cumcm_lab import qimen_timeline as qt  # noqa: E402


def _project(tmp_path):
    for d in ("code", "results", "figures", "paper"):
        (tmp_path / d).mkdir()
    (tmp_path / "results/q1.json").write_text(json.dumps({"rmse": 12.345, "n": 523}), encoding="utf-8")
    (tmp_path / "code/a.py").write_text("print(1)", encoding="utf-8")
    (tmp_path / "figures/f.png").write_bytes(b"\x89PNG")
    (tmp_path / "paper/main.tex").write_text("误差 RMSE 为 12.35", encoding="utf-8")
    return tmp_path


def test_stage_of_path():
    assert qt.stage_of_path("code/x.py") == "实验"
    assert qt.stage_of_path("figures/a.png") == "出图"
    assert qt.stage_of_path("paper/main.tex") == "写作"
    assert qt.stage_of_path("paper/main.pdf") == "排版"
    assert qt.stage_of_path("summary.md") == "交付"
    assert qt.stage_of_path("qimen-trace.jsonl") is None


def test_collect_without_trace_warns(tmp_path):
    data = qt.collect(_project(tmp_path))
    st = {s["name"]: s for s in data["stages"]}
    assert st["实验"]["status"] == "推测" and st["实验"]["no_skill"]
    assert st["写作"]["status"] == "推测"
    assert "✅" not in qt.stage_bar(data)
    nums = {n["key"]: n["in_paper"] for n in st["实验"]["numbers"]}
    assert nums == {"rmse": True, "n": False}
    text = qt.render_text(data)
    assert "未调用奇门技能" in text and "没有 qimen-trace.jsonl" in text


def test_trace_roundtrip_and_block(tmp_path, capsys):
    p = _project(tmp_path)
    qt.main(["trace", str(p), "--skill", "qimen-experiment", "--event", "start", "--note", "跑Q1"])
    out = capsys.readouterr().out
    assert "【奇门 3/8 · 实验 · qimen-experiment】开始：跑Q1" in out and "▶实验" in out
    assert out.count("▶") == 1
    qt.main(["trace", str(p), "--skill", "qimen-experiment", "--outputs", "results/q1.json",
             "--number", "RMSE=12.35", "--next", "出图"])
    out = capsys.readouterr().out
    assert "【奇门 3/8 · 实验】完成：产出 results/q1.json / 关键数字 RMSE=12.35；下一步：出图" in out
    rows = [json.loads(x) for x in (p / qt.TRACE).read_text(encoding="utf-8").splitlines()]
    assert [r["event"] for r in rows] == ["start", "end"]
    assert set(rows[0]) >= {"time", "skill", "stage", "inputs", "outputs", "status", "note"}
    st = {s["name"]: s for s in qt.collect(p)["stages"]}
    assert st["实验"]["skills"] == ["qimen-experiment"] and st["实验"]["status"] == "完成"


def test_no_output_must_show_reason(tmp_path, capsys):
    qt.main(["trace", str(tmp_path), "--skill", "qimen-figure", "--status", "未产出", "--note", "数据缺失"])
    out = capsys.readouterr().out
    assert "无（原因：数据缺失）" in out
    st = {s["name"]: s for s in qt.collect(tmp_path)["stages"]}
    assert st["出图"]["status"] == "未产出"


def test_parse_session(tmp_path):
    lines = [
        json.dumps({"type": "session", "id": "s1", "cwd": str(tmp_path)}),
        json.dumps({"type": "tool/call", "time": 1792602749688, "data": {"name": "skill", "arguments": json.dumps({"name": "qimen-router"})}}),
        json.dumps({"type": "tool/call", "time": 1792602749700, "data": {"name": "read", "arguments": json.dumps({"file_path": "C:\\x\\qimen-figure\\SKILL.md"})}}),
        json.dumps({"type": "tool/call", "time": 1792602749800, "data": {"name": "write", "arguments": json.dumps({"file_path": str(tmp_path / "code" / "a.py"), "content": "x"})}}),
        json.dumps({"type": "tool/call", "time": 1792602749900, "data": {"name": "pwsh", "arguments": json.dumps({"command": "python code\\a.py"})}}),
        json.dumps({"type": "tool/call", "time": 1792602749950, "data": {"name": "subagent", "arguments": json.dumps({"description": "Q2"})}}),
        "not json",
    ]
    f = tmp_path / "session.v4.jsonl"
    f.write_text("\n".join(lines), encoding="utf-8")
    s = qt.parse_session(qt.session_lines(tmp_path), tmp_path)
    assert s["skills"] == ["qimen-router", "qimen-figure"] and s["subagents"] == 1
    assert any(e.get("file") == "code/a.py" and e["stage"] == "实验" for e in s["events"])



def test_html_offline(tmp_path):
    p = _project(tmp_path)
    assert qt.main(["timeline", str(p)]) == 0
    h = (p / "timeline.html").read_text(encoding="utf-8")
    assert "<script" not in h and "cdn" not in h.lower()
    assert "奇门流程时间线" in h and 'href="figures/f.png"' in h and "未调用奇门技能" in h


def test_cli_text_runs_as_script(tmp_path):
    p = _project(tmp_path)
    r = subprocess.run([sys.executable, str(ROOT / "src/cumcm_lab/qimen_timeline.py"), "timeline", str(p), "--text"],
                       capture_output=True)
    assert r.returncode == 0 and "奇门进度" in r.stdout.decode("utf-8")


def test_find_session_matches_cwd(tmp_path):
    proj = tmp_path / "proj"
    proj.mkdir()
    sdir = tmp_path / "sessions" / "--proj--" / "session-1"
    sdir.mkdir(parents=True)
    (sdir / "session.v4.jsonl").write_text(json.dumps({"type": "session", "cwd": str(proj)}) + "\n", encoding="utf-8")
    other = tmp_path / "sessions" / "--x--" / "session-2"
    other.mkdir(parents=True)
    (other / "session.v4.jsonl").write_text(json.dumps({"type": "session", "cwd": "Z:\\nope"}) + "\n", encoding="utf-8")
    assert qt.find_session(proj, tmp_path / "sessions") == sdir


def test_inputs_and_false_matches():
    assert qt.stage_of_path("data/raw/a/test.pdf") == "读题"
    assert qt.stage_of_path("data/x/img.jpg") == "读题"
    assert qt.stage_of_path("xlsx_preview.txt") != "审查"
    assert qt.stage_of_path("results/PAPER_INNOVATION_SUMMARY.json") != "交付"
    assert qt.stage_of_path("paper_review.md") == "审查"
    keys = [k for k, _ in qt.scalar_numbers({"source_span": {"start": 9}, "rmse": 2.5, "page": 30})]
    assert keys == ["rmse"]


def test_restart_after_end_returns_to_in_progress(tmp_path, capsys):
    p = tmp_path
    qt.main(["trace", str(p), "--skill", "qimen-experiment", "--event", "start", "--note", "第一次"])
    capsys.readouterr()
    qt.main(["trace", str(p), "--skill", "qimen-experiment", "--event", "end", "--status", "完成", "--note", "第一次做完"])
    capsys.readouterr()
    st = {s["name"]: s for s in qt.collect(p)["stages"]}
    assert st["实验"]["status"] == "完成" and st["实验"]["attempt"] == 1
    qt.main(["trace", str(p), "--skill", "qimen-experiment", "--event", "start", "--note", "重跑"])
    out = capsys.readouterr().out
    assert "【奇门 3/8 · 实验 · qimen-experiment】开始（第2次）：重跑" in out
    assert "▶实验" in out
    st = {s["name"]: s for s in qt.collect(p)["stages"]}
    assert st["实验"]["status"] == "进行中" and st["实验"]["attempt"] == 2
    text = qt.render_text(qt.collect(p))
    assert "进行中 · 第2次" in text
    assert "[完成" not in text.split("3/8 实验")[1].splitlines()[0]
    qt.main(["trace", str(p), "--skill", "qimen-experiment", "--event", "end", "--status", "failed", "--note", "第二次求解失败"])
    capsys.readouterr()
    st = {s["name"]: s for s in qt.collect(p)["stages"]}
    assert st["实验"]["status"] == "失败" and st["实验"]["attempt"] == 2


def test_failed_status_is_not_complete(tmp_path, capsys):
    p = tmp_path
    qt.main(["trace", str(p), "--skill", "qimen-experiment", "--event", "end",
             "--status", "failed", "--note", "求解器无解"])
    out = capsys.readouterr().out
    head, bar = out.splitlines()[:2]
    assert head == "【奇门 3/8 · 实验】失败：求解器无解"
    assert "完成" not in head and "❌实验" in bar
    saved = json.loads((p / qt.TRACE).read_text(encoding="utf-8").splitlines()[0])
    assert saved["status"] == "失败"
    text = qt.render_text(qt.collect(p))
    assert "[失败]" in text and "❌实验" in text and "未产出" not in text
    q = tmp_path / "gap"
    q.mkdir()
    qt.main(["trace", str(q), "--skill", "qimen-figure", "--status", "未产出", "--note", "数据缺失"])
    out2 = capsys.readouterr().out
    assert "⚠出图" in out2 and "❌" not in out2
    st = {s["name"]: s for s in qt.collect(q)["stages"]}
    assert st["出图"]["status"] == "未产出"
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / qt.TRACE).write_text(json.dumps(
        {"skill": "qimen-experiment", "stage": "实验", "event": "end", "status": "failed", "note": "崩了"}) + "\n",
        encoding="utf-8")
    st = {s["name"]: s for s in qt.collect(raw)["stages"]}
    assert st["实验"]["status"] == "失败"
    assert "❌实验" in qt.stage_bar(qt.collect(raw))


def test_trace_file_blocks_promoting_files_to_done(tmp_path):
    p = _project(tmp_path)
    qt.main(["trace", str(p), "--skill", "qimen-analysis", "--event", "start", "--note", "只开了读题"])
    data = qt.collect(p)
    st = {s["name"]: s for s in data["stages"]}
    assert st["读题"]["status"] == "进行中"
    assert st["实验"]["status"] == "未开始"
    assert st["出图"]["status"] == "未开始"
    assert st["写作"]["status"] == "未开始"
    assert any(f["rel"] == "results/q1.json" for f in st["实验"]["files"])
    bar = qt.stage_bar(data)
    assert "▶读题" in bar and "✅" not in bar
    # 空的 trace 文件也算有记录，不能靠文件升成完成
    empty = tmp_path / "empty"
    empty.mkdir()
    _project(empty)
    (empty / qt.TRACE).write_text("", encoding="utf-8")
    st = {s["name"]: s for s in qt.collect(empty)["stages"]}
    assert st["实验"]["status"] == "未开始" and st["写作"]["status"] == "未开始"


def test_without_trace_guess_is_not_checkmark(tmp_path):
    data = qt.collect(_project(tmp_path))
    st = {s["name"]: s for s in data["stages"]}
    assert st["实验"]["status"] == "推测"
    assert st["出图"]["status"] == "推测"
    assert st["写作"]["status"] == "推测"
    assert st["读题"]["status"] == "无证据"
    assert st["审查"]["status"] == "未开始"
    bar = qt.stage_bar(data)
    assert "✅" not in bar
    assert "❔实验" in bar and "❔出图" in bar and "❔写作" in bar
    text = qt.render_text(data)
    assert "[推测]" in text and "已写进论文" not in text


def test_number_boundary_and_rounding_label(tmp_path):
    assert qt.number_in_text("编号312", 12) is False
    assert qt.number_in_text("正好 12 个", 12) is True
    assert qt.number_in_text("误差 RMSE 为 12.35", 12.345) is True
    assert qt.number_in_text("约 12.3", 12.345) is True
    assert qt.number_in_text("看到112.35和12.351", 12.35) is False
    assert qt.number_in_text("n=5230", 523) is False
    assert qt.number_in_text("n=523", 523) is True
    assert qt.number_in_text("误差 12.35", 12) is False
    p = tmp_path
    (p / "paper").mkdir()
    (p / "results").mkdir()
    (p / "paper" / "main.tex").write_text("编号 312。误差 12.35。", encoding="utf-8")
    (p / "results" / "q.json").write_text(json.dumps({"total": 12, "rmse": 12.345}), encoding="utf-8")
    data = qt.collect(p)
    st = {s["name"]: s for s in data["stages"]}
    nums = {n["key"]: n["in_paper"] for n in st["实验"]["numbers"]}
    assert nums["total"] is False and nums["rmse"] is True
    text = qt.render_text(data)
    assert "论文中找到同值" in text and "论文中没找到同值" in text
    assert "已写进论文" not in text and "完整溯源" not in text
    html = qt.render_html(data)
    assert "论文中找到同值" in html and "已写进论文" not in html


def test_deliverable_file_kinds():
    assert qt.is_result_file("results/q1.json")
    assert qt.is_result_file("results/q1.csv")
    assert qt.is_result_file("tables/baseline.csv")
    assert not qt.is_result_file("data/raw/results/secret.csv")
    assert not qt.is_result_file("code/a.py")
    assert not qt.is_result_file("qimen-project.json")
    assert qt.is_paper_source("paper/main.tex")
    assert qt.is_paper_source("paper/main.md")
    assert not qt.is_paper_source("summary.md")
    assert not qt.is_paper_source("paper_review.md")
    assert qt.is_final_pdf("paper/main.pdf")
    assert not qt.is_final_pdf("data/raw/a.pdf")
    assert not qt.is_final_pdf("figures/a.pdf")
    assert not qt.is_final_pdf("paper/fig1.pdf")


def _end(project, skill, capsys=None):
    qt.main(["trace", str(project), "--skill", skill, "--event", "end", "--status", "完成", "--note", "结束"])
    if capsys is not None:
        capsys.readouterr()


def test_end_record_does_not_green_paper_or_delivery(tmp_path, capsys):
    p = tmp_path
    skills = [
        "qimen-analysis", "qimen-modeling", "qimen-experiment", "qimen-figure",
        "qimen-argument", "qimen-review", "qimen-typesetter", "qimen-delivery",
    ]
    for sk in skills[:-1]:
        _end(p, sk, capsys)
    qt.main(["trace", str(p), "--skill", "qimen-delivery", "--event", "end", "--status", "完成",
             "--outputs", "paper/main.pdf", "--note", "交付"])
    out = capsys.readouterr().out
    head = out.splitlines()[0]
    assert head == "【奇门 8/8 · 交付】⚠ 已结束但缺少：结果文件、论文源文件、最终 PDF"
    assert "完成" not in head
    data = qt.collect(p)
    st = {s["name"]: s for s in data["stages"]}
    for name in ("读题", "建模", "实验", "出图"):
        assert st[name]["status"] == "完成"
    gap = ["结果文件", "论文源文件", "最终 PDF"]
    for name in ("写作", "审查", "交付"):
        assert st[name]["status"] == "缺成果"
        assert st[name]["missing"] == gap
    assert st["排版"]["status"] == "失败"
    assert data["overall_status"] == "缺成果"
    assert data["missing_artifacts"] == gap
    text = qt.render_text(data)
    assert "⚠ 已结束但缺少：结果文件、论文源文件、最终 PDF" in text
    bar = qt.stage_bar(data)
    assert "✅写作" not in bar and "✅审查" not in bar and "✅排版" not in bar and "✅交付" not in bar
    assert "⚠写作" in bar and "⚠交付" in bar
    assert "✅读题" in bar and "✅实验" in bar
    html = qt.render_html(data)
    assert "⚠ 已结束但缺少：结果文件、论文源文件、最终 PDF" in html
    assert 'class="card 缺成果"' in html
    assert 'class="card 完成"' in html


def test_missing_list_names_only_the_gaps(tmp_path, capsys):
    p = _project(tmp_path)
    (p / "figures").mkdir(exist_ok=True)
    (p / "figures" / "plot.pdf").write_bytes(b"%PDF-1.4\n")
    (p / "data" / "raw").mkdir(parents=True)
    (p / "data" / "raw" / "problem.pdf").write_bytes(b"%PDF-1.4\n")
    (p / "summary.md").write_text("这是交付说明，不是论文", encoding="utf-8")
    _end(p, "qimen-delivery", capsys)
    data = qt.collect(p)
    st = {s["name"]: s for s in data["stages"]}
    assert st["交付"]["status"] == "缺成果"
    assert st["交付"]["missing"] == ["最终 PDF"]
    assert data["overall_status"] == "缺成果"
    text = qt.render_text(data)
    assert "⚠ 已结束但缺少：最终 PDF" in text
    assert "已结束但缺少：结果文件" not in text
    assert "已结束但缺少：论文源文件" not in text
    assert "✅交付" not in qt.stage_bar(data)


def test_real_artifacts_let_paper_stages_complete(tmp_path, capsys, monkeypatch):
    # File-presence state rendering is tested here; real PDF checks live in test_paper_check.
    from cumcm_lab import paper_check
    monkeypatch.setattr(paper_check, "check_paper", lambda *a: {"status": "passed", "warnings": []})
    p = tmp_path
    (p / "results").mkdir()
    (p / "paper").mkdir()
    (p / "results" / "q1.csv").write_text("rmse\n1.25\n", encoding="utf-8")
    (p / "paper" / "main.md").write_text("# 论文\nrmse 1.25\n", encoding="utf-8")
    (p / "paper" / "main.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
    for sk in ("qimen-analysis", "qimen-modeling", "qimen-experiment", "qimen-figure",
               "qimen-argument", "qimen-review", "qimen-typesetter", "qimen-delivery"):
        qt.main(["trace", str(p), "--skill", sk, "--event", "end", "--status", "完成", "--note", "有成果"])
        out = capsys.readouterr().out
        assert "完成：产出" in out.splitlines()[0]
        assert "已结束但缺少" not in out
    data = qt.collect(p)
    st = {s["name"]: s for s in data["stages"]}
    for name in qt.STAGES:
        assert st[name]["status"] == "完成"
        assert st[name]["missing"] == []
    assert "已结束但缺少" not in qt.render_text(data)
    bar = qt.stage_bar(data)
    assert "✅写作" in bar and "✅交付" in bar and "⚠" not in bar
    assert data["overall_status"] == "完成"


def test_empty_files_and_later_pdf_do_not_clear_failed_check(tmp_path, capsys):
    p = tmp_path
    (p / "results").mkdir()
    (p / "paper").mkdir()
    (p / "results" / "q1.json").write_text("", encoding="utf-8")
    (p / "paper" / "main.tex").write_text("", encoding="utf-8")
    (p / "paper" / "main.pdf").write_bytes(b"")
    _end(p, "qimen-typesetter", capsys)
    st = {s["name"]: s for s in qt.collect(p)["stages"]}
    assert st["排版"]["status"] == "失败"
    (p / "results" / "q1.json").write_text('{"rmse": 1.5}', encoding="utf-8")
    (p / "paper" / "main.tex").write_text("rmse 1.5", encoding="utf-8")
    (p / "paper" / "main.pdf").write_bytes(b"%PDF-1.4\n")
    data = qt.collect(p)
    st = {s["name"]: s for s in data["stages"]}
    assert st["排版"]["status"] == "失败"
    assert data["overall_status"] == "未完成"
    assert "已结束但缺少" not in qt.render_text(data)


def test_failed_delivery_stays_failed_when_artifacts_missing(tmp_path, capsys):
    p = tmp_path
    qt.main(["trace", str(p), "--skill", "qimen-delivery", "--event", "end",
             "--status", "failed", "--note", "打包失败"])
    out = capsys.readouterr().out
    assert out.splitlines()[0] == "【奇门 8/8 · 交付】失败：打包失败"
    assert "已结束但缺少" not in out
    data = qt.collect(p)
    st = {s["name"]: s for s in data["stages"]}
    assert st["交付"]["status"] == "失败"
    assert data["overall_status"] == "未完成"
    assert "❌交付" in qt.stage_bar(data)


def test_stage_order_puts_typesetting_before_review():
    assert qt.STAGES.index("写作") < qt.STAGES.index("排版") < qt.STAGES.index("审查") < qt.STAGES.index("交付")
    assert qt.SKILL_STAGE["qimen-typesetter"] == "排版"
    assert qt.SKILL_STAGE["qimen-review"] == "审查"


def test_review_without_pdf_is_not_complete(tmp_path, capsys):
    p = tmp_path
    (p / "results").mkdir()
    (p / "paper").mkdir()
    (p / "results" / "q1.csv").write_text("a\n1\n", encoding="utf-8")
    (p / "paper" / "main.tex").write_text("正文", encoding="utf-8")
    qt.main(["trace", str(p), "--skill", "qimen-review", "--event", "end", "--status", "完成", "--note", "审完"])
    head = capsys.readouterr().out.splitlines()[0]
    assert head.startswith("【奇门 7/8 · 审查】")
    assert "已结束但缺少" in head and "最终 PDF" in head
    assert "完成：产出" not in head
    data = qt.collect(p)
    st = {s["name"]: s for s in data["stages"]}
    assert st["审查"]["status"] == "缺成果"
    assert "最终 PDF" in st["审查"]["missing"]
    assert "✅审查" not in qt.stage_bar(data)


def test_review_before_pdf_stays_missing_after_pdf_appears(tmp_path, capsys):
    p = tmp_path
    (p / "results").mkdir()
    (p / "paper").mkdir()
    (p / "results" / "q1.csv").write_text("a\n1\n", encoding="utf-8")
    (p / "paper" / "main.tex").write_text("正文", encoding="utf-8")
    row = {
        "time": "2020-01-01T00:00:00+09:00", "skill": "qimen-review", "stage": "审查",
        "event": "end", "status": "完成", "note": "早于 PDF",
        "inputs": [], "outputs": [], "numbers": {},
    }
    (p / qt.TRACE).write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    (p / "paper" / "main.pdf").write_bytes(b"%PDF-1.4\n%%EOF\n")
    data = qt.collect(p)
    st = {s["name"]: s for s in data["stages"]}
    assert st["审查"]["status"] == "缺成果"
    assert st["审查"]["missing"] == ["最终 PDF"]
    assert data["overall_status"] == "缺成果"
    assert "最终 PDF" in data["missing_artifacts"]
    assert "已结束但缺少：最终 PDF" in qt.render_text(data)
    assert "✅审查" not in qt.stage_bar(data)
    qt.main(["trace", str(p), "--skill", "qimen-review", "--event", "end", "--status", "完成", "--note", "看过 PDF"])
    capsys.readouterr()
    data = qt.collect(p)
    st = {s["name"]: s for s in data["stages"]}
    assert st["审查"]["status"] == "完成"
    assert st["审查"]["missing"] == []


def test_typesetter_progress_is_stage_six(tmp_path, capsys):
    p = tmp_path
    qt.main(["trace", str(p), "--skill", "qimen-typesetter", "--event", "start", "--note", "出 PDF"])
    head = capsys.readouterr().out.splitlines()[0]
    assert head.startswith("【奇门 6/8 · 排版 · qimen-typesetter】开始")


def test_experiment_complete_does_not_need_pdf(tmp_path, capsys):
    p = tmp_path
    qt.main(["trace", str(p), "--skill", "qimen-experiment", "--event", "end",
             "--status", "完成", "--note", "只跑了实验"])
    out = capsys.readouterr().out
    assert "完成：产出" in out.splitlines()[0]
    assert "已结束但缺少" not in out
    data = qt.collect(p)
    st = {s["name"]: s for s in data["stages"]}
    assert st["实验"]["status"] == "完成"
    assert st["交付"]["status"] == "未开始"
    assert data["overall_status"] == "未完成"
    bar = qt.stage_bar(data)
    assert "✅实验" in bar and "✅交付" not in bar and "⚠" not in bar


# ================================================================ 1.1.2 四项可视化升级测试
import io
import os
import tempfile
import time
import unittest
import zipfile
from contextlib import redirect_stdout
from unittest.mock import patch


def _write_minimal_docx(path: Path, paragraphs: list[str]) -> None:
    body = "".join(
        f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", xml.encode("utf-8"))


class TimelineOptimizationsUnitTests(unittest.TestCase):
    def test_opt1_trace_auto_refreshes_html_and_watch_has_no_script(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            with redirect_stdout(io.StringIO()):
                rc = qt.main(["trace", str(p), "--skill", "qimen-analysis", "--event", "start", "--note", "拆题"])
            self.assertEqual(rc, 0)
            html_file = p / "timeline.html"
            self.assertTrue(html_file.is_file())
            h1 = html_file.read_text(encoding="utf-8")
            self.assertIn("▶读题", h1)
            self.assertNotIn("<script", h1.lower())

            p2 = Path(td) / "nohtml"
            with redirect_stdout(io.StringIO()):
                qt.main(["trace", str(p2), "--skill", "qimen-analysis", "--event", "start", "--no-html"])
            self.assertFalse((p2 / "timeline.html").exists())

            with redirect_stdout(io.StringIO()):
                qt.main(["timeline", str(p), "--watch", "7"])
            h_watch = html_file.read_text(encoding="utf-8")
            self.assertIn('<meta http-equiv="refresh" content="7">', h_watch)
            self.assertNotIn("<script", h_watch.lower())
            self.assertNotIn("cdn", h_watch.lower())

    def test_opt1_cli_auto_trace_tracks_real_runs_without_polluting_stdout(self) -> None:
        from cumcm_lab import qimen_cli

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "real_proj"
            (proj / "outputs").mkdir(parents=True)
            buf = io.StringIO()
            with (
                patch.object(sys, "argv", ["qimen", "prediction", "run", "--project", str(proj), "--config", "c.yaml"]),
                patch.object(qimen_cli, "inspect_runtime_origin", return_value={"contaminated": False}),
                patch("cumcm_lab.cli.main", return_value=0),
                redirect_stdout(buf),
            ):
                rc = qimen_cli.main()
            self.assertEqual(rc, 0)
            self.assertEqual(buf.getvalue(), "")
            self.assertTrue((proj / "qimen-trace.jsonl").is_file())
            self.assertTrue((proj / "timeline.html").is_file())
            st = {s["name"]: s for s in qt.collect(proj)["stages"]}
            self.assertEqual(st["实验"]["status"], "完成")

    def test_opt2_per_question_progress_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "outputs").mkdir()
            (p / "figures").mkdir()
            (p / "paper").mkdir()
            manifest = {
                "questions": {
                    "Q1": {
                        "baseline": "seasonal_naive",
                        "validation": {"backtest_folds": 3},
                        "metrics": {"rmse": 3.14159},
                    },
                    "问题二": {
                        "metrics": {"obj": 98.5},
                    },
                }
            }
            (p / "outputs" / "results-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
            (p / "figures" / "q1_forecast.png").write_bytes(b"\x89PNG\r\n")
            (p / "paper" / "main.tex").write_text("本文针对问题一建立预测模型，RMSE 为 3.14。", encoding="utf-8")

            data = qt.collect(p)
            q_map = {q["id"]: q for q in data["questions"]}
            self.assertIn("Q1", q_map)
            self.assertIn("Q2", q_map)
            self.assertTrue(q_map["Q1"]["baseline"])
            self.assertTrue(q_map["Q1"]["result"])
            self.assertTrue(q_map["Q1"]["validation"])
            self.assertTrue(q_map["Q1"]["figure"])
            self.assertTrue(q_map["Q1"]["in_paper"])
            self.assertIn("rmse=3.142", q_map["Q1"]["headline"])

            self.assertFalse(q_map["Q2"]["baseline"])
            self.assertTrue(q_map["Q2"]["result"])
            self.assertFalse(q_map["Q2"]["in_paper"])

            txt = qt.render_text(data)
            self.assertIn("分问闭环：", txt)
            self.assertIn("Q1 [基线✓ 结果✓ 验证✓ 配图✓ 入文✓]", txt)
            h = qt.render_html(data)
            self.assertIn("分问闭环看板", h)
            self.assertNotIn("<script", h.lower())

    def test_opt3_manifest_audit_noisy_keys_and_docx_paper(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "outputs").mkdir()
            (p / "results").mkdir()
            (p / "paper").mkdir()
            (p / "results" / "q1_cfg.json").write_text(
                json.dumps({"random_state": 42, "seed": 2026, "epochs": 100, "mape": 0.085}),
                encoding="utf-8",
            )
            (p / "outputs" / "paper-fidelity.json").write_text(
                json.dumps({"passed": True, "untraced_numbers": [], "language_findings": ["绝对最优"]}),
                encoding="utf-8",
            )
            (p / "outputs" / "claim-evidence-ledger.json").write_text(
                json.dumps({"claims": [{"id": "c1"}, {"id": "c2"}]}),
                encoding="utf-8",
            )
            _write_minimal_docx(p / "paper" / "main.docx", ["问题一模型误差 MAPE 为 8.5%，效果良好。"])

            data = qt.collect(p)
            st = {s["name"]: s for s in data["stages"]}
            keys = [n["key"] for n in st["实验"]["numbers"]]
            self.assertEqual(keys, ["mape"])
            self.assertTrue(st["实验"]["numbers"][0]["in_paper"])
            self.assertTrue(data["paper_audit"]["present"])
            self.assertTrue(data["paper_audit"]["fidelity_ok"])
            self.assertEqual(data["paper_audit"]["untraced_count"], 0)
            self.assertEqual(data["paper_audit"]["overclaim_count"], 1)

            # Pure Word project satisfies deliverable gates without requiring .pdf
            self.assertEqual(qt.deliverable_gaps(p, qt.walk_files(p)), [])
            txt = qt.render_text(data)
            self.assertIn("论文核验：", txt)
            self.assertIn("保真门禁：通过", txt)

    def test_opt4_multi_harness_session_discovery_and_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proj = root / "contest_proj"
            proj.mkdir()
            sessions = root / "sessions"

            # 1) Codex session
            codex_file = sessions / "2026" / "11" / "11" / "rollout-codex.jsonl"
            codex_file.parent.mkdir(parents=True)
            codex_lines = [
                json.dumps({"timestamp": "2026-11-11T03:00:00Z", "type": "session_meta",
                            "payload": {"id": "cx-1", "cwd": str(proj)}}),
                json.dumps({"timestamp": "2026-11-11T03:01:00Z", "type": "response_item",
                            "payload": {"type": "function_call", "name": "shell_command",
                                        "arguments": "cat C:/x/.agents/skills/qimen-modeling/SKILL.md && python code/solve_q1.py"}}),
                json.dumps({"timestamp": "2026-11-11T03:02:00Z", "type": "response_item",
                            "payload": {"type": "function_call", "name": "spawn_agent", "arguments": "verifier"}}),
            ]
            codex_file.write_text("\n".join(codex_lines), encoding="utf-8")
            parsed_cx = qt.parse_session(qt.session_lines(codex_file), proj)
            self.assertEqual(parsed_cx["harness"], "Codex")
            self.assertIn("qimen-modeling", parsed_cx["skills"])
            self.assertEqual(parsed_cx["subagents"], 1)
            self.assertEqual(qt.find_session(proj, sessions), codex_file)

            # 2) Newer Antigravity transcript overrides older Codex session in auto discovery
            ag_file = sessions / "conv-1" / ".system_generated" / "logs" / "transcript.jsonl"
            ag_file.parent.mkdir(parents=True)
            ag_step = {
                "step_index": 1,
                "source": "MODEL",
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-11-11T12:10:00+09:00",
                "tool_calls": [
                    {"name": "read_file", "args": {"Path": "C:/x/.gemini/config/skills/qimen-figure/SKILL.md"}},
                    {"name": "write_file", "args": {"Path": str(proj / "figures" / "fig1.py")}},
                    {"name": "invoke_subagent", "args": {"Role": "Figure QA"}},
                ],
            }
            ag_file.write_text(json.dumps(ag_step, ensure_ascii=False) + "\n", encoding="utf-8")
            os.utime(ag_file, (time.time() + 10, time.time() + 10))
            self.assertEqual(qt.find_session(proj, sessions), ag_file)

            data = qt.collect(proj, ag_file)
            self.assertEqual(data["session"]["harness"], "Antigravity")
            self.assertIn("qimen-figure", data["session"]["skills"])
            self.assertEqual(data["session"]["subagents"], 1)
            self.assertIn("Antigravity 会话：", qt.render_text(data))

    def test_113_real_domain_manifest_experiment_and_tight_in_paper(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            for sub in ("outputs", "paper", "experiments/runs/exp-q5"):
                (p / sub).mkdir(parents=True)
            manifest = {
                "questions": {
                    "Q1": {
                        "status": "validated",
                        "baseline_comparison": {"naive": {"rmse": 5.1}},
                        "figures": ["figures/q1_pred.png"],
                        "metrics": {"rmse": 2.345},
                        "key_results": {"horizon_sum": 128.4},
                    },
                    "Q2": {
                        "status": "validated",
                        "baseline_comparison": {"greedy": {"objective_value": 180.0}},
                        "feasibility": {"feasible": True},
                        "figures": ["figures/q2_opt.png"],
                        "objective_value": 142.75,
                    },
                    "Q3": {
                        "validation": {"status": "passed", "gates": {"baseline_present": True}},
                        "figures": ["figures/q3_stat.png"],
                        "primary_results": {"ate": 0.312},
                    },
                    "Q4": {
                        "baseline_comparison": {"equal_weight": {}},
                        "rank_stability": {"spearman": 0.94},
                        "figures": ["figures/q4_eval.png"],
                        "top_objects": [{"name": "方案甲", "score": 0.876, "rank": 1}],
                    },
                }
            }
            (p / "outputs" / "results-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
            exp_q5 = {
                "question_id": "Q5",
                "status": "selected",
                "baseline_method": "moving_average",
                "sensitivity_completed": True,
                "output_files": [{"kind": "figure", "path": "figures/q5_sens.png"}],
                "objective_value": 55.2,
            }
            (p / "experiments" / "runs" / "exp-q5" / "experiment.json").write_text(
                json.dumps(exp_q5, ensure_ascii=False), encoding="utf-8"
            )
            paper_src = "\n".join([
                "## 4.1 问题一预测模型与结果",
                "针对问题二，本文求得最优调度目标值为 142.75。",
                "此外，问题三的拓展讨论留待后续分析，问题五亦将在附录补充。",
                r"\subsection{问题四综合评价结果分析}",
                "综合评价结果显示方案甲综合得分 0.876 位列第一，秩相关系数为 0.94。",
            ])
            (p / "paper" / "main.md").write_text(paper_src, encoding="utf-8")

            data = qt.collect(p)
            q_map = {q["id"]: q for q in data["questions"]}
            for qid in ("Q1", "Q2", "Q3", "Q4", "Q5"):
                self.assertIn(qid, q_map)
                self.assertTrue(q_map[qid]["baseline"], msg=qid)
                self.assertTrue(q_map[qid]["result"], msg=qid)
                self.assertTrue(q_map[qid]["validation"], msg=qid)
                self.assertTrue(q_map[qid]["figure"], msg=qid)

            self.assertTrue(q_map["Q1"]["in_paper"])
            self.assertTrue(q_map["Q2"]["in_paper"])
            self.assertFalse(q_map["Q3"]["in_paper"])
            self.assertTrue(q_map["Q4"]["in_paper"])
            self.assertFalse(q_map["Q5"]["in_paper"])
            self.assertIn("objective_value=142.8", q_map["Q2"]["headline"])
            self.assertIn("ate=0.312", q_map["Q3"]["headline"])
            self.assertIn("top1_score=0.876", q_map["Q4"]["headline"])

            st = {s["name"]: s for s in data["stages"]}
            num_keys = {n["key"] for n in st["实验"]["numbers"]}
            self.assertIn("Q2.objective_value", num_keys)
            self.assertIn("Q3.ate", num_keys)
            self.assertIn("Q4.top1_score", num_keys)
            self.assertFalse(any("rank" == k.rsplit(".", 1)[-1] for k in num_keys))

    def test_113_cli_auto_trace_distinguishes_handoff_wait_from_failure(self) -> None:
        from cumcm_lab import qimen_cli

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "agent_proj"
            (proj / "modeling-agent" / "m1").mkdir(parents=True)
            (proj / "paper-run" / "p1" / "state").mkdir(parents=True)

            def fake_modeling_wait() -> int:
                (proj / "modeling-agent" / "m1" / "result.json").write_text(
                    json.dumps({"state": "WAITING_INPUT"}), encoding="utf-8"
                )
                return 1

            with (
                patch.object(sys, "argv", ["qimen", "modeling", "run", "--project", str(proj)]),
                patch.object(qimen_cli, "inspect_runtime_origin", return_value={"contaminated": False}),
                patch("cumcm_lab.cli.main", side_effect=fake_modeling_wait),
            ):
                rc1 = qimen_cli.main()
            self.assertEqual(rc1, 1)
            st1 = {s["name"]: s for s in qt.collect(proj)["stages"]}
            self.assertEqual(st1["建模"]["status"], "进行中")

            def fake_paper_human() -> int:
                (proj / "paper-run" / "p1" / "state" / "run-result.json").write_text(
                    json.dumps({"state": "NEEDS_HUMAN"}), encoding="utf-8"
                )
                return 5

            with (
                patch.object(sys, "argv", ["qimen", "paper", "build", "--project", str(proj)]),
                patch.object(qimen_cli, "inspect_runtime_origin", return_value={"contaminated": False}),
                patch("cumcm_lab.cli.main", side_effect=fake_paper_human),
            ):
                rc2 = qimen_cli.main()
            self.assertEqual(rc2, 5)
            st2 = {s["name"]: s for s in qt.collect(proj)["stages"]}
            self.assertEqual(st2["写作"]["status"], "进行中")

            def fake_modeling_fail() -> int:
                (proj / "modeling-agent" / "m1" / "result.json").write_text(
                    json.dumps({"state": "FAILED"}), encoding="utf-8"
                )
                return 1

            with (
                patch.object(sys, "argv", ["qimen", "modeling", "run", "--project", str(proj)]),
                patch.object(qimen_cli, "inspect_runtime_origin", return_value={"contaminated": False}),
                patch("cumcm_lab.cli.main", side_effect=fake_modeling_fail),
            ):
                rc3 = qimen_cli.main()
            self.assertEqual(rc3, 1)
            st3 = {s["name"]: s for s in qt.collect(proj)["stages"]}
            self.assertEqual(st3["建模"]["status"], "失败")

    def test_113_session_auto_ignores_prose_and_timeline_inspection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proj = root / "target_proj"
            proj.mkdir()
            sessions = root / "sessions"

            codex_file = sessions / "2026" / "11" / "12" / "rollout-work.jsonl"
            codex_file.parent.mkdir(parents=True)
            codex_file.write_text(
                json.dumps({"type": "session_meta", "payload": {"id": "cx-work", "cwd": str(proj)}}) + "\n",
                encoding="utf-8",
            )

            ag_audit = sessions / "conv-audit" / ".system_generated" / "logs" / "transcript.jsonl"
            ag_audit.parent.mkdir(parents=True)
            audit_lines = [
                json.dumps({"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT",
                            "content": f"顺便检查一下 {proj} 的进度"}),
                json.dumps({"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE",
                            "content": f"正在查看 {proj}",
                            "tool_calls": [{"name": "run_command", "args": {"CommandLine": f"qimen timeline {proj} --session auto"}}]}),
            ]
            ag_audit.write_text("\n".join(audit_lines) + "\n", encoding="utf-8")
            os.utime(ag_audit, (time.time() + 20, time.time() + 20))

            self.assertEqual(qt.find_session(proj, sessions), codex_file)
