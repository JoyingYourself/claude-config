"""check_drift.py 单元测试 —— 路径展开 / 页归类 / 三方比对 / 退出码。"""

from __future__ import annotations

import json
from pathlib import Path


# ------------------------------------------------------------ 路径展开

def test_expand_plain_path(cd):
    out = cd.expand_physical("~/alpha/proj")
    assert len(out) == 1
    assert out[0].name == "proj"


def test_expand_brace_path(cd):
    """`~/x/{CLAUDE.md, .claude/}` → 两个候选,尾部斜杠要去掉。"""
    out = cd.expand_physical("~/alpha/{CLAUDE.md, .claude/}")
    assert len(out) == 2
    assert out[0].name == "CLAUDE.md"
    assert out[1].name == ".claude"


def test_expand_glob_path(cd, tmp_path):
    (tmp_path / "a.md").write_text("x", encoding="utf-8")
    (tmp_path / "b.md").write_text("y", encoding="utf-8")
    out = cd.expand_physical(str(tmp_path / "*.md"))
    assert len(out) == 2


def test_expand_glob_no_match_returns_empty(cd, tmp_path):
    assert cd.expand_physical(str(tmp_path / "*.nope")) == []


def test_expand_empty_returns_empty(cd):
    assert cd.expand_physical("") == []


# ------------------------------------------------------------ 页解析

def test_resolve_page_prefers_md_then_dir(cd, tmp_path):
    (tmp_path / "A").mkdir()
    (tmp_path / "A.md").write_text("---\n---\n", encoding="utf-8")
    ok, kind = cd.resolve_page(tmp_path, "A")
    assert ok and kind == "页"

    (tmp_path / "B").mkdir()
    ok2, kind2 = cd.resolve_page(tmp_path, "B")
    assert ok2 and kind2 == "目录"


def test_resolve_page_missing(cd, tmp_path):
    ok, kind = cd.resolve_page(tmp_path, "nope")
    assert not ok and kind == ""


def test_classify_page_buckets(cd):
    declared = {"Alpha/proj-one", "Beta/strategy-c"}
    assert cd.classify_page("Alpha/proj-one", declared) == "declared"
    # 容器页:它是某个声明路径的祖先
    assert cd.classify_page("Alpha", declared) == "parent"
    # 内容页:它在某个声明路径之下
    assert cd.classify_page("Alpha/proj-one/文件映射/x.py", declared) == "child"
    # 完全不沾边
    assert cd.classify_page("Beta/orphan-page", declared) == "orphan"


def test_list_vault_pages_excludes_the_table_itself(cd, tmp_path):
    (tmp_path / "00-项目判定总表.md").write_text("x", encoding="utf-8")
    (tmp_path / "Alpha").mkdir()
    (tmp_path / "Alpha" / "proj-one.md").write_text("x", encoding="utf-8")
    pages = cd.list_vault_pages(tmp_path)
    assert "Alpha/proj-one" in pages
    assert all("00-项目判定总表" not in p for p in pages)


# ------------------------------------------------------------ 孤儿折叠

def test_collapse_orphans_folds_subtree(cd):
    """整棵子树孤儿 → 折叠成 1 组,后代单独计数。"""
    groups = cd.collapse_orphans([
        "Claude-config", "Claude-config/hooks", "Claude-config/hooks/a.py",
        "Claude-config/skills/B", "Other",
    ])
    assert [g["root"] for g in groups] == ["Claude-config", "Other"]
    assert groups[0]["total"] == 4 and groups[0]["descendants"] == 3
    assert groups[1]["total"] == 1 and groups[1]["descendants"] == 0


def test_collapse_orphans_folds_only_on_real_ancestor(cd):
    """只有「祖先页本身也在孤儿集里」才折叠。

    `A/x` 与 `A/z` 是兄弟,但父页 `A` 不在集合里(它通常是 parent 桶的容器页,
    或被表正常声明)—— 此时**不应**臆造一个 A 根,否则会把无关页错误合并。
    真实场景(目录改名)里顶层页本身必为孤儿,故能正确折叠。
    """
    groups = cd.collapse_orphans(["A/x", "B/y", "A/z"])
    assert {g["root"] for g in groups} == {"A/x", "A/z", "B/y"}

    # 顶层页也在集合里 → 折叠
    folded = cd.collapse_orphans(["A", "A/x", "A/z", "B/y"])
    assert {g["root"] for g in folded} == {"A", "B/y"}
    assert folded[0]["total"] == 3


def test_collapse_orphans_empty(cd):
    assert cd.collapse_orphans([]) == []


def test_collapse_orphans_lossless(cd):
    """折叠不能丢页:各组 total 之和 == 输入页数。"""
    pages = ["A", "A/b", "A/b/c", "D", "E/f"]
    groups = cd.collapse_orphans(pages)
    assert sum(g["total"] for g in groups) == len(pages)


def test_render_reports_collapsed_groups(cd, tmp_path):
    """渲染报告必须给出「N 组 / M 页」而非逐条刷屏。"""
    real = tmp_path / "p"
    real.mkdir()
    table = tmp_path / "00-项目判定总表.md"
    table.write_text(
        "## W1 · X\n\n> 物理根:`tmp` · **1 项**\n\n"
        "| # | 项目 | 是否项目 | 类型 | 档案位 | 物理路径 |\n"
        "|---|---|---|---|---|---|\n"
        f"| 1 | p | 是 | 工程型 | X/p | {real} |\n",
        encoding="utf-8",
    )
    v = _mkvault(tmp_path, ["X/p", "Ghost", "Ghost/sub/a", "Ghost/sub/b"])
    out = cd.render(cd.check(table, v, physical_check=False))
    assert "1 组 / 3 页" in out
    assert "含 2 个后代" in out
    assert "已按同源折叠" in out


# ------------------------------------------------------------ 三方比对

def _mkvault(tmp_path: Path, pages: list[str], dirs: list[str] | None = None) -> Path:
    for d in dirs or []:
        (tmp_path / d).mkdir(parents=True, exist_ok=True)
    for rel in pages:
        f = tmp_path / f"{rel}.md"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("---\ntype: page\n---\n", encoding="utf-8")
    return tmp_path


def test_check_reports_missing_pages(cd, sample_table, tmp_path):
    vault = _mkvault(tmp_path, ["Alpha/proj-one", "Beta/strategy-c"])
    report = cd.check(sample_table, vault, physical_check=False)
    got = {m["archive"] for m in report["missing_page"]}
    assert "Gamma/ClaudeConfig" in got
    assert "总结/record-d" in got
    assert "Alpha/proj-one" not in got


def test_check_reports_orphan_pages(cd, sample_table, tmp_path):
    vault = _mkvault(
        tmp_path,
        ["Alpha/proj-one", "Alpha/research-a", "Beta/strategy-c",
         "总结/record-d", "Gamma/ClaudeConfig", "Beta/孤儿页"],
    )
    report = cd.check(sample_table, vault, physical_check=False)
    assert "Beta/孤儿页" in report["orphan_pages"]


def test_check_orphan_excludes_parent_and_child_pages(cd, sample_table, tmp_path):
    """容器页(祖先)与内容页(后代)都不算孤儿。"""
    vault = _mkvault(
        tmp_path,
        ["Alpha", "Alpha/proj-one", "Alpha/research-a", "Beta/strategy-c",
         "总结/record-d", "Gamma/ClaudeConfig",
         "Alpha/proj-one/文件映射/main.py"],
    )
    report = cd.check(sample_table, vault, physical_check=False)
    assert report["orphan_pages"] == []
    assert "Alpha" in report["page_buckets"]["parent"]
    assert "Alpha/proj-one/文件映射/main.py" in report["page_buckets"]["child"]


def test_check_carries_structure_problems(cd, sample_table, tmp_path):
    vault = _mkvault(tmp_path, [])
    report = cd.check(sample_table, vault, physical_check=False)
    assert any("W3" in p for p in report["structure_problems"])
    assert report["counts"]["drift_total"] > 0


def test_check_physical_missing_and_present(cd, tmp_path):
    """用真实存在的 tmp 路径构造表,验证物理检查两侧。"""
    real = tmp_path / "real"
    real.mkdir()
    table = tmp_path / "00-项目判定总表.md"
    table.write_text(
        "## W1 · X\n\n> 物理根:`tmp` · **2 项**\n\n"
        "| # | 项目 | 是否项目 | 类型 | 档案位 | 物理路径 |\n"
        "|---|---|---|---|---|---|\n"
        f"| 1 | good | 是 | 工程型 | X/good | {real} |\n"
        f"| 2 | gone | 是 | 工程型 | X/gone | {tmp_path / 'nope'} |\n",
        encoding="utf-8",
    )
    v = _mkvault(tmp_path, ["X/good", "X/gone"])
    report = cd.check(table, v, physical_check=True)
    missing = {m["row"].split()[-1] for m in report["missing_physical"]}
    assert "gone" in missing
    assert "good" not in missing


def test_check_physical_checks_non_project_rows(cd, tmp_path):
    """`否` 行同样必须校验物理路径。

    2026-10-20 事故: W4/W5 的 `否` 行路径失效,因只查 build 行而长期隐形。
    """
    real = tmp_path / "real"
    real.mkdir()
    table = tmp_path / "00-项目判定总表.md"
    table.write_text(
        "## W1 · X\n\n> 物理根:`tmp` · **2 项**\n\n"
        "| # | 项目 | 是否项目 | 类型 | 档案位 | 物理路径 |\n"
        "|---|---|---|---|---|---|\n"
        f"| 1 | good | 否 | — | — | {real} |\n"
        f"| 2 | gone | 否 | — | — | {tmp_path / 'nope'} |\n",
        encoding="utf-8",
    )
    vault = _mkvault(tmp_path, [])
    report = cd.check(table, vault, physical_check=True)
    missing = {m["row"].split()[-1] for m in report["missing_physical"]}
    assert "gone" in missing
    assert "good" not in missing
    assert report["counts"]["physical_checked"] == 2
    assert report["counts"]["drift_total"] >= 1


def test_check_physical_skips_dash_rows(cd, tmp_path):
    """`物理路径 = —` 的行不参与物理检查。"""
    table = tmp_path / "00-项目判定总表.md"
    table.write_text(
        "## W1 · X\n\n> 物理根:`tmp` · **1 项**\n\n"
        "| # | 项目 | 是否项目 | 类型 | 档案位 | 物理路径 |\n"
        "|---|---|---|---|---|---|\n"
        "| 1 | no-physical | 否 | — | — | — |\n",
        encoding="utf-8",
    )
    vault = _mkvault(tmp_path, [])
    report = cd.check(table, vault, physical_check=True)
    assert report["missing_physical"] == []
    assert report["counts"]["physical_checked"] == 0


def test_check_counts_research_separately(cd, sample_table, tmp_path):
    """研究型不计入 build(走独立环节),但仍在 declared 集合里。"""
    vault = _mkvault(tmp_path, ["Alpha/research-a"])
    report = cd.check(sample_table, vault, physical_check=False)
    assert report["counts"]["research"] == 1
    assert "Alpha/research-a" in report["page_buckets"]["declared"]
    assert "Alpha/research-a" not in report["orphan_pages"]


# ------------------------------------------------------------ 渲染 / CLI

def test_render_shows_totals(cd, sample_table, tmp_path):
    vault = _mkvault(tmp_path, ["Alpha/proj-one"])
    out = cd.render(cd.check(sample_table, vault, physical_check=False))
    assert "漂移合计" in out
    assert "表有档案位但笔记未建" in out


def test_cli_exit_2_when_drift(cd, sample_table, tmp_path, capsys):
    vault = _mkvault(tmp_path, [])
    rc = cd.main(
        ["--table", str(sample_table), "--vault-root", str(vault), "--no-physical"]
    )
    assert rc == 2
    assert "漂移合计" in capsys.readouterr().out


def test_cli_exit_0_when_clean(cd, tmp_path, capsys):
    real = tmp_path / "p"
    real.mkdir()
    table = tmp_path / "00-项目判定总表.md"
    table.write_text(
        "## W1 · X\n\n> 物理根:`tmp` · **1 项**\n\n"
        "| # | 项目 | 是否项目 | 类型 | 档案位 | 物理路径 |\n"
        "|---|---|---|---|---|---|\n"
        f"| 1 | p | 是 | 工程型 | X/p | {real} |\n",
        encoding="utf-8",
    )
    vault = _mkvault(tmp_path, ["X/p"])
    rc = cd.main(["--table", str(table), "--vault-root", str(vault)])
    assert rc == 0
    assert "三方一致" in capsys.readouterr().out


def test_cli_exit_1_on_missing_table(cd, tmp_path):
    assert cd.main(["--table", str(tmp_path / "nope.md")]) == 1


def test_cli_writes_report_files(cd, sample_table, tmp_path):
    vault = _mkvault(tmp_path, ["Alpha/proj-one"])
    out = tmp_path / "reports"
    cd.main(
        ["--table", str(sample_table), "--vault-root", str(vault),
         "--no-physical", "--output-dir", str(out)]
    )
    assert (out / "drift-report.md").is_file()
    payload = json.loads((out / "drift-report.json").read_text(encoding="utf-8"))
    assert payload["counts"]["rows"] == 7


def test_cli_json_format(cd, sample_table, tmp_path, capsys):
    vault = _mkvault(tmp_path, [])
    cd.main(
        ["--table", str(sample_table), "--vault-root", str(vault),
         "--no-physical", "--format", "json"]
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["counts"]["build"] == 4
