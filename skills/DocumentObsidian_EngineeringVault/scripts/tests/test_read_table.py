"""read_table.py 单元测试 —— 解析 / 校验 / 派生 / 退出码。"""

from __future__ import annotations

import json
from pathlib import Path

# ------------------------------------------------------------ 单元格工具

def test_split_cells_strips_pipes_and_space(rt):
    assert rt.split_cells("| a | b |") == ["a", "b"]
    assert rt.split_cells("|a|b|") == ["a", "b"]


def test_is_separator_accepts_width_padded_dashes(rt):
    """渲染器按列宽补横线后首格可能是 `--` 而不是 `---`,必须仍判为分隔行。"""
    assert rt.is_separator(["--", "----", "---"])
    assert rt.is_separator(["---", ":--:", "---"])
    assert not rt.is_separator(["1", "proj", "是"])


def test_is_separator_rejects_data_row(rt):
    assert not rt.is_separator(["是", "-", "—"])


def test_empty_markers(rt):
    for v in ("", "  ", "—", "-", "N/A"):
        assert rt.is_empty(v), v
    assert not rt.is_empty("工程型")


def test_child_prefix_detection(rt):
    assert rt.is_child("└ vision-bridge")
    assert not rt.is_child("ClaudeCode-MCP_related")
    assert rt.clean_project("└ vision-bridge") == "vision-bridge"
    assert rt.clean_project("  └  multi  ") == "multi"
    assert rt.clean_project("plain") == "plain"


# ------------------------------------------------------------ 解析

def test_parse_sections_and_rows(rt, sample_table):
    sections = rt.parse_table(sample_table.read_text(encoding="utf-8"))
    assert [s["workarea"] for s in sections] == ["W1", "W2", "W3"]
    assert [len(s["rows"]) for s in sections] == [3, 3, 1]
    assert [s["declared"] for s in sections] == [3, 3, 5]


def test_parse_row_fields(rt, sample_table):
    sections = rt.parse_table(sample_table.read_text(encoding="utf-8"))
    r = sections[0]["rows"][0]
    assert r["n"] == 1
    assert r["project"] == "proj-one"
    assert r["is_project"] == "是"
    assert r["type"] == "工程型"
    assert r["archive"] == "Alpha/proj-one"
    assert r["physical"] == "~/alpha/proj-one"
    assert r["is_child"] is False


def test_parse_child_row(rt, sample_table):
    sections = rt.parse_table(sample_table.read_text(encoding="utf-8"))
    r = sections[0]["rows"][1]
    assert r["is_child"] is True
    assert r["name"] == "sub-mod"
    assert r["is_project"] == "否"


def test_parse_ignores_header_and_separator(rt, sample_table):
    """表头(#)与分隔行不得计入数据行 —— 0916 曾因这两行静默丢过数据。"""
    sections = rt.parse_table(sample_table.read_text(encoding="utf-8"))
    for sec in sections:
        assert all(r["project"] != "#" for r in sec["rows"])
        assert all(not rt.is_separator([r["project"]]) for r in sec["rows"])


def test_parse_empty_text_returns_nothing(rt):
    assert rt.parse_table("") == []
    assert rt.parse_table("# 没有 W 段\n\n正文\n") == []


# ------------------------------------------------------------ 校验

def test_validate_clean_table_reports_declared_mismatch(rt, sample_table):
    """夹具里 W3 声明 5 项实际 1 行 → 必须报出来。"""
    sections = rt.parse_table(sample_table.read_text(encoding="utf-8"))
    problems = rt.validate(sections)
    assert any("W3" in p and "声明 5" in p for p in problems)
    # W1/W2 声明与实际相符 → 不应出现在问题里
    assert not any("W1" in p for p in problems)
    assert not any("W2" in p for p in problems)


def test_validate_detects_numbering_gap(rt, gap_table):
    sections = rt.parse_table(gap_table.read_text(encoding="utf-8"))
    problems = rt.validate(sections)
    assert any("编号不连续" in p for p in problems)


def test_validate_detects_inconsistent_no_row(rt, inconsistent_table):
    """`否` 行的 类型/档案位 应为 —,填了就是内部不一致。"""
    sections = rt.parse_table(inconsistent_table.read_text(encoding="utf-8"))
    problems = rt.validate(sections)
    assert any("否行类型应为" in p for p in problems)


def test_validate_flags_unknown_type(rt, tmp_path):
    text = (
        "## W1 · X\n\n> 物理根:`~/x/` · **1 项**\n\n"
        "| # | 项目 | 是否项目 | 类型 | 档案位 | 物理路径 |\n"
        "|---|---|---|---|---|---|\n"
        "| 1 | p | 是 | 神秘型 | X/p | ~/x/p |\n"
    )
    p = tmp_path / "t.md"
    p.write_text(text, encoding="utf-8")
    problems = rt.validate(rt.parse_table(text))
    assert any("6 型体系" in x for x in problems)


def test_validate_flags_missing_archive_for_build_type(rt, tmp_path):
    text = (
        "## W1 · X\n\n> 物理根:`~/x/` · **1 项**\n\n"
        "| # | 项目 | 是否项目 | 类型 | 档案位 | 物理路径 |\n"
        "|---|---|---|---|---|---|\n"
        "| 1 | p | 是 | 工程型 | — | ~/x/p |\n"
    )
    problems = rt.validate(rt.parse_table(text))
    assert any("档案位为空" in x for x in problems)


# ------------------------------------------------------------ 派生

def test_derive_buckets_types(rt, sample_table):
    sections = rt.parse_table(sample_table.read_text(encoding="utf-8"))
    d = rt.derive(sections)
    assert len(d["build"]) == 4          # 工程型 + 策略型 + 记录型 + Claude-config
    assert len(d["research"]) == 1       # 研究型
    # 否行(1) + 数据型(1) = 2
    assert len(d["skipped"]) == 2
    assert {x["type"] for x in d["build"]} == {
        "工程型", "策略型", "记录型", "Claude-config",
    }


def test_derive_carries_workarea(rt, sample_table):
    sections = rt.parse_table(sample_table.read_text(encoding="utf-8"))
    d = rt.derive(sections)
    assert {x["workarea"] for x in d["build"]} == {"W1", "W2", "W3"}


# ------------------------------------------------------------ 摘要 / CLI

def test_summarize_marks_declared_mismatch(rt, sample_table):
    sections = rt.parse_table(sample_table.read_text(encoding="utf-8"))
    out = rt.summarize(sections, rt.validate(sections))
    assert "声明不符" in out
    assert "W1 · Alpha" in out


def test_cli_returns_2_on_structure_problem(rt, sample_table, capsys):
    rc = rt.main(["--table", str(sample_table)])
    assert rc == 2
    assert "W3" in capsys.readouterr().out


def test_cli_returns_0_on_clean_table(rt, tmp_path, capsys):
    text = (
        "## W1 · X\n\n> 物理根:`~/x/` · **1 项**\n\n"
        "| # | 项目 | 是否项目 | 类型 | 档案位 | 物理路径 |\n"
        "|---|---|---|---|---|---|\n"
        "| 1 | p | 是 | 工程型 | X/p | ~/x/p |\n"
    )
    p = tmp_path / "ok.md"
    p.write_text(text, encoding="utf-8")
    assert rt.main(["--table", str(p)]) == 0
    assert "✅" in capsys.readouterr().out


def test_cli_returns_1_on_missing_table(rt, tmp_path):
    assert rt.main(["--table", str(tmp_path / "nope.md")]) == 1


def test_cli_json_output_is_parseable(rt, sample_table, capsys):
    rt.main(["--table", str(sample_table), "--format", "json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["header"]["workareas"] == 3
    assert payload["header"]["rows"] == 7


def test_cli_writes_snapshot_to_output_dir(rt, sample_table, tmp_path):
    out = tmp_path / "reports"
    rt.main(["--table", str(sample_table), "--output-dir", str(out)])
    snap = json.loads((out / "table-snapshot.json").read_text(encoding="utf-8"))
    assert snap["header"]["rows"] == 7


def test_default_table_path_points_into_vault(rt):
    p = rt.default_table_path()
    assert p.name == "00-项目判定总表.md"
    assert "01-工程维护" in str(p)
    # 不得把用户目录名写死成字面量(避免硬编码 PII 路径)
    assert not Path(rt.__file__).read_text(encoding="utf-8").startswith("/Users/")
