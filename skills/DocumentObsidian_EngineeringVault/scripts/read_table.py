#!/usr/bin/env python3
"""只读解析工程维护「项目判定总表」,输出结构化 JSON 或 Markdown 摘要。

判定总表是工程维护体系的 SSOT(唯一事实源),由**用户**维护。
本脚本对它**只读** —— 永不写表、不建平行表。

用法:
    python3 scripts/read_table.py                      # 用默认路径,打印摘要
    python3 scripts/read_table.py --format json        # 输出 JSON
    python3 scripts/read_table.py --table <路径>        # 指定表(测试用)
    python3 scripts/read_table.py --output-dir reports # 同时落盘

退出码:
    0 = 读到表且校验通过
    1 = 表不存在 / 解析失败
    2 = 读到表但**结构校验不通过**(声明数≠实际数 / 编号不连续 / 列数≠6)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------- 常量

COLUMNS = ["n", "project", "is_project", "type", "archive", "physical"]

SECTION_RE = re.compile(r"^##\s+(W\d+)\s*[·・]?\s*(.*)$")
DECLARED_RE = re.compile(r"\*\*(\d+)\s*项\*\*")

# 「建档型」—— 这些类型才需要建页(研究型走独立环节,数据型不建)
BUILD_TYPES = {"工程型", "Claude-config", "策略型", "记录型"}
# 「排除型」—— 不建页 / 不走本 skill
SKIP_TYPES = {"研究型", "数据型"}
ALL_TYPES = BUILD_TYPES | SKIP_TYPES

CHILD_PREFIX = "└"

EMPTY_MARKERS = {"", "—", "-", "–", "N/A", "n/a"}


# ---------------------------------------------------------------- 工具

def default_table_path() -> Path:
    """判定总表的默认位置(vault `01-工程维护/` 下)。"""
    return (
        Path.home()
        / "AccumulatingWisdom"
        / "vault_JoyingYourself"
        / "01-工程维护"
        / "00-项目判定总表.md"
    )


def split_cells(line: str) -> list[str]:
    """把一行 markdown 表格切成单元格(去首尾竖线 + strip)。"""
    return [c.strip() for c in line.strip().strip("|").split("|")]


def is_separator(cells: list[str]) -> bool:
    """判断是否为表格分隔行。

    注意:分隔行会被渲染器按列宽补横线,首格可能是 `--` 而非 `---`,
    所以**不能**用 `startswith('---')` 判断,必须逐格验证字符合法性。
    """
    if not cells:
        return False
    for c in cells:
        if not c:
            continue
        if not set(c) <= {"-", ":"} or "-" not in c:
            return False
    return True


def is_empty(value: str) -> bool:
    """判定单元格是否为空(含 `—` 等占位符)。"""
    return value.strip() in EMPTY_MARKERS


def is_child(project: str) -> bool:
    """判断项目名是否带 `└ ` 子项前缀。"""
    return project.strip().startswith(CHILD_PREFIX)


def clean_project(project: str) -> str:
    """剥掉 `└ ` 前缀,得到纯项目名。"""
    name = project.strip()
    if name.startswith(CHILD_PREFIX):
        name = name[len(CHILD_PREFIX):]
    return name.strip()


# ---------------------------------------------------------------- 解析

def parse_table(text: str) -> list[dict]:
    """解析全表 → 段落列表。每段含 name / declared / rows / 校验字段。"""
    sections: list[dict] = []
    current: dict | None = None

    for raw in text.splitlines():
        line = raw.rstrip()

        m = SECTION_RE.match(line)
        if m:
            current = {
                "workarea": m.group(1),
                "name": f"{m.group(1)} · {m.group(2)}".strip(" ·"),
                "declared": None,
                "rows": [],
            }
            sections.append(current)
            continue

        if current is None:
            continue

        # 段头声明数(> 物理根:... · **N 项**)
        if current["declared"] is None:
            d = DECLARED_RE.search(line)
            if d:
                current["declared"] = int(d.group(1))
                continue

        if not line.startswith("|"):
            continue

        cells = split_cells(line)
        if len(cells) != len(COLUMNS):
            continue  # 段内其他小表 / 非主表行
        if is_separator(cells):
            continue
        if cells[0] == "#":  # 表头行
            continue

        current["rows"].append(
            {
                "n": int(cells[0]) if cells[0].isdigit() else None,
                "project": cells[1],
                "name": clean_project(cells[1]),
                "is_child": is_child(cells[1]),
                "is_project": cells[2],
                "type": cells[3],
                "archive": cells[4],
                "physical": cells[5],
            }
        )

    return sections


def validate(sections: list[dict]) -> list[str]:
    """结构校验 → 问题清单(空列表 = 通过)。"""
    problems: list[str] = []

    for sec in sections:
        name = sec["name"]
        rows = sec["rows"]

        if sec["declared"] is None:
            problems.append(f"{name}: 段头未声明「N 项」")
        elif sec["declared"] != len(rows):
            problems.append(
                f"{name}: 段头声明 {sec['declared']} 项 vs 实际 {len(rows)} 行"
            )

        nums = [r["n"] for r in rows]
        if None in nums:
            problems.append(f"{name}: 存在无法解析的编号 → {nums}")
        elif nums != list(range(1, len(rows) + 1)):
            problems.append(f"{name}: 编号不连续 → {nums}")

        for r in rows:
            tag = f"{name}#{r['n']} {r['name']}"
            if r["is_project"] == "是":
                if r["type"] in BUILD_TYPES and is_empty(r["archive"]):
                    problems.append(f"{tag}: 建档型但档案位为空")
                if is_empty(r["type"]):
                    problems.append(f"{tag}: 是·类型为空")
            elif r["is_project"] == "否":
                if not is_empty(r["type"]):
                    problems.append(f"{tag}: 否行类型应为 —,实为 {r['type']}")
            else:
                problems.append(f"{tag}: 「是否项目」取值异常 → {r['is_project']}")

            if r["type"] not in ALL_TYPES and not is_empty(r["type"]):
                problems.append(f"{tag}: 类型不在 6 型体系内 → {r['type']}")

    return problems


# ---------------------------------------------------------------- 派生视图

def derive(sections: list[dict]) -> dict:
    """从段落列表派生 skill 需要的视图。"""
    build: list[dict] = []
    research: list[dict] = []
    skipped: list[dict] = []

    for sec in sections:
        for r in sec["rows"]:
            item = dict(r, workarea=sec["workarea"], section=sec["name"])
            if r["is_project"] != "是":
                skipped.append(item)
            elif r["type"] in BUILD_TYPES:
                build.append(item)
            elif r["type"] == "研究型":
                research.append(item)
            else:  # 数据型
                skipped.append(item)

    return {
        "build": build,
        "research": research,
        "skipped": skipped,
    }


def summarize(sections: list[dict], problems: list[str]) -> str:
    """人读摘要。"""
    lines = ["# 判定总表 · 读取摘要", ""]
    lines.append(f"{'段':34}{'行':>5}{'声明':>6}{'建档':>6}{'研究':>6}")
    lines.append("-" * 60)

    total = 0
    for sec in sections:
        rows = sec["rows"]
        total += len(rows)
        d = sec["declared"]
        b = sum(1 for r in rows if r["is_project"] == "是" and r["type"] in BUILD_TYPES)
        r_ = sum(1 for r in rows if r["is_project"] == "是" and r["type"] == "研究型")
        mark = "" if d == len(rows) else "  ← 声明不符"
        lines.append(f"{sec['name']:34}{len(rows):>5}{str(d):>6}{b:>6}{r_:>6}{mark}")

    lines.append("-" * 60)
    lines.append(f"{'合计':34}{total:>5}")
    lines.append("")
    if problems:
        lines.append(f"⚠️  结构校验: {len(problems)} 条问题")
        for p in problems:
            lines.append(f"  - {p}")
    else:
        lines.append("✅ 结构校验: 通过")
    return "\n".join(lines)


# ---------------------------------------------------------------- CLI

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="只读解析工程维护「项目判定总表」(SSOT 只读,绝不写表)"
    )
    p.add_argument(
        "--table",
        default=str(default_table_path()),
        help="判定总表路径(默认 vault `01-工程维护/00-项目判定总表.md`)",
    )
    p.add_argument(
        "--format", choices=["summary", "json"], default="summary", help="输出格式"
    )
    p.add_argument(
        "--output-dir",
        default="",
        help="若非空,把结果写入该目录(默认 reports/,勿写 scripts/)",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    path = Path(args.table).expanduser()

    if not path.is_file():
        print(f"[read_table] 表不存在: {path}", file=sys.stderr)
        return 1

    text = path.read_text(encoding="utf-8")
    sections = parse_table(text)
    if not sections:
        print(f"[read_table] 未解析出任何 W 段落: {path}", file=sys.stderr)
        return 1

    problems = validate(sections)
    derived = derive(sections)
    header = {
        "table": str(path),
        "workareas": len(sections),
        "rows": sum(len(s["rows"]) for s in sections),
        "counts": {
            "build": len(derived["build"]),
            "research": len(derived["research"]),
            "skipped": len(derived["skipped"]),
        },
        "problems": problems,
    }

    if args.format == "json":
        payload = json.dumps(
            {"header": header, "sections": sections}, ensure_ascii=False, indent=2
        )
        print(payload)
    else:
        print(summarize(sections, problems))

    if args.output_dir:
        out = Path(args.output_dir).expanduser()
        out.mkdir(parents=True, exist_ok=True)
        (out / "table-snapshot.json").write_text(
            json.dumps(
                {"header": header, "sections": sections}, ensure_ascii=False, indent=2
            ),
            encoding="utf-8",
        )
        print(f"[read_table] 已写入 {out / 'table-snapshot.json'}", file=sys.stderr)

    # 有表可读 → 0;结构校验不过 → 2
    return 0 if not problems else 2


if __name__ == "__main__":
    raise SystemExit(main())
