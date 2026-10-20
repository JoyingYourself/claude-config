#!/usr/bin/env python3
"""三方漂移检测:判定总表 ↔ vault 笔记 ↔ 物理路径。

物理路径存在性检查覆盖**所有声明了 `物理路径` 的行**(含 `是否项目=否`),
不再只查建档型 —— `否` 行的改名/移动同样是漂移。

模式 C(存量同步)的确定性检测器。**只读** —— 只报问题,不改任何文件;
修复动作由 SKILL.md 定义的流程(客观选项制 + 用户勾选)驱动。

用法:
    python3 scripts/check_drift.py                    # 全文检测,打印报告
    python3 scripts/check_drift.py --format json
    python3 scripts/check_drift.py --output-dir reports
    python3 scripts/check_drift.py --vault-root <路径> --table <路径>

退出码:
    0 = 无漂移
    1 = 读不到表 / vault
    2 = 检出漂移(数量见报告)
"""

from __future__ import annotations

import argparse
import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from read_table import (  # noqa: E402
    BUILD_TYPES,
    default_table_path,
    derive,
    is_empty,
    parse_table,
    validate,
)

# 判定总表自身不是项目档案,不算孤儿
NON_PAGE_BASENAMES = {"00-项目判定总表"}


# ---------------------------------------------------------------- 路径展开

def expand_physical(raw: str) -> list[Path]:
    """把表里的物理路径展开成可测路径列表。

    支持三种写法:
      - `~/a/b`            普通路径
      - `~/a/{x, y}`       花括号多文件(如 CLAUDE.md + .claude/)
      - `~/a/*`            通配
    """
    raw = raw.strip()
    if not raw:
        return []
    p = str(Path(raw).expanduser()) if raw.startswith("~") else raw

    if "{" in p and "}" in p:
        pre, rest = p.split("{", 1)
        inner, post = rest.split("}", 1)
        return [Path(pre + item.strip().rstrip("/") + post) for item in inner.split(",")]

    if "*" in p:
        return [Path(x) for x in glob.glob(p)]

    return [Path(p)]


def page_candidates(vault_root: Path, archive: str) -> list[Path]:
    """档案位可能对应的笔记页形态:同名页 `.md` 或同名目录。"""
    base = vault_root / archive
    return [base.with_suffix(".md"), base]


def resolve_page(vault_root: Path, archive: str) -> tuple[bool, str]:
    """返回 (是否存在, 命中的形态描述)。"""
    for cand in page_candidates(vault_root, archive):
        if cand.exists():
            kind = "页" if cand.suffix == ".md" else "目录"
            return True, kind
    return False, ""


# ---------------------------------------------------------------- 检测

def list_vault_pages(vault_root: Path, exclude: Path | None = None) -> list[str]:
    """vault 内全部笔记的「无后缀相对路径」清单。

    判定总表自身住在 vault 里,但它**不是项目档案** —— 按文件名常量 + 传入的
    实际表路径双重排除(表可能被改名或被临时指到别处)。
    """
    pages: list[str] = []
    skip = {exclude.resolve()} if exclude is not None else set()
    for md in vault_root.rglob("*.md"):
        if md.resolve() in skip:
            continue
        rel = md.relative_to(vault_root).with_suffix("")
        if rel.name in NON_PAGE_BASENAMES:
            continue
        pages.append(str(rel))
    return sorted(pages)


def collapse_orphans(pages: list[str]) -> list[dict]:
    """把同源的孤儿页折叠成一条。

    一个目录改名会让**整棵子树**同时变孤儿(如 `Claude-config/` 53 个文件)。
    逐条列出会刷屏且掩盖根因 —— 折叠成「顶层页 + 后代计数」,让根因浮出来。
    """
    ordered = sorted(pages)
    roots: list[str] = []
    for p in ordered:
        if any(p.startswith(r + "/") for r in roots):
            continue          # 已被某个祖先孤儿覆盖
        roots.append(p)

    out: list[dict] = []
    for r in roots:
        members = [p for p in ordered if p == r or p.startswith(r + "/")]
        out.append({"root": r, "total": len(members), "descendants": len(members) - 1})
    return out


def classify_page(rel: str, declared: set[str]) -> str:
    """把笔记页归类:declared(表内直接声明) / parent(声明路径的祖先) / child / orphan。"""
    if rel in declared:
        return "declared"
    for d in declared:
        if d.startswith(rel + "/"):
            return "parent"      # 容器页(如 `中邮金市` 容器的 folder-note)
        if rel.startswith(d + "/"):
            return "child"       # 声明路径下的内容页(如 文件映射/xxx)
    return "orphan"


def check(
    table_path: Path,
    vault_root: Path,
    physical_check: bool = True,
) -> dict:
    """执行三方比对,返回报告字典。"""
    text = table_path.read_text(encoding="utf-8")
    sections = parse_table(text)
    problems = validate(sections)
    derived = derive(sections)

    # declared 集合:所有非空档案位
    declared: set[str] = set()
    for sec in sections:
        for r in sec["rows"]:
            if not is_empty(r["archive"]):
                declared.add(r["archive"])

    missing_page: list[dict] = []
    missing_physical: list[dict] = []
    archive_owner: dict[str, list[str]] = {}

    for item in derived["build"]:
        tag = f"{item['workarea']}#{item['n']} {item['name']}"
        archive = item["archive"]
        archive_owner.setdefault(archive, []).append(tag)

        ok, kind = resolve_page(vault_root, archive)
        if not ok:
            missing_page.append({"row": tag, "archive": archive})

    # 物理存在性:检查**所有**声明了 `物理路径` 的行,而不只是建档型。
    # `否` 行(容器 / 模块 / 数据 / 个人资料)同样可能因改名/移动而失效,
    # 只在「是」行上检查会留下长期盲区(2026-10-20 事故)。
    physical_checked = 0
    if physical_check:
        for sec in sections:
            for row in sec["rows"]:
                if is_empty(row["physical"]):
                    continue
                physical_checked += 1
                tag = f"{sec['workarea']}#{row['n']} {row['name']}"
                cands = expand_physical(row["physical"])
                if not cands:
                    missing_physical.append(
                        {"row": tag, "physical": row["physical"], "reason": "无匹配"}
                    )
                else:
                    gone = [str(c) for c in cands if not c.exists()]
                    if gone:
                        missing_physical.append(
                            {"row": tag, "physical": row["physical"],
                             "reason": "; ".join(gone)}
                        )

    duplicate_archive = [
        {"archive": a, "rows": owners} for a, owners in archive_owner.items() if len(owners) > 1
    ]

    # 孤儿页
    pages = list_vault_pages(vault_root, exclude=table_path)
    buckets = {"declared": [], "parent": [], "child": [], "orphan": []}
    for rel in pages:
        buckets[classify_page(rel, declared)].append(rel)

    drift_count = (
        len(problems)
        + len(missing_page)
        + len(missing_physical)
        + len(duplicate_archive)
        + len(buckets["orphan"])
    )

    return {
        "table": str(table_path),
        "vault_root": str(vault_root),
        "counts": {
            "sections": len(sections),
            "rows": sum(len(s["rows"]) for s in sections),
            "build": len(derived["build"]),
            "research": len(derived["research"]),
            "declared_pages": len(declared),
            "physical_checked": physical_checked,
            "vault_pages": len(pages),
            "orphan_pages": len(buckets["orphan"]),
            "drift_total": drift_count,
        },
        "structure_problems": problems,
        "missing_page": missing_page,
        "missing_physical": missing_physical,
        "duplicate_archive": duplicate_archive,
        "orphan_pages": buckets["orphan"],
        "orphan_groups": collapse_orphans(buckets["orphan"]),
        "page_buckets": buckets,
    }


# ---------------------------------------------------------------- 渲染

def render(report: dict) -> str:
    c = report["counts"]
    out = ["# 漂移检测报告(表 ↔ 笔记 ↔ 物理)", ""]
    out.append(
        f"表: {report['table']}\n"
        f"vault: {report['vault_root']}\n"
        f"行数 {c['rows']} · 建档型 {c['build']} · 研究型 {c['research']} · "
        f"声明档案位 {c['declared_pages']} · 物理检查 {c['physical_checked']} 行 · "
        f"vault 实有页 {c['vault_pages']}"
    )
    out.append("")

    def block(title: str, items: list, fmt) -> None:
        icon = "✅" if not items else "⚠️"
        out.append(f"## {icon} {title}: {len(items)} 条")
        for it in items:
            out.append(f"  - {fmt(it)}")
        out.append("")

    block("结构校验(声明数/编号/类型/档案位)", report["structure_problems"], lambda x: x)
    block("表有档案位但笔记未建", report["missing_page"],
          lambda x: f"{x['row']} → {x['archive']}")
    block("物理路径不存在", report["missing_physical"],
          lambda x: f"{x['row']} → {x['physical']}  ({x['reason']})")
    block("档案位重复", report["duplicate_archive"],
          lambda x: f"{x['archive']} ← {', '.join(x['rows'])}")
    groups = report.get("orphan_groups", [])
    orphan_total = len(report["orphan_pages"])
    icon = "✅" if not groups else "⚠️"
    out.append(f"## {icon} 孤儿页(表内无对应行 → 待裁定撤出或改表): "
               f"{len(groups)} 组 / {orphan_total} 页")
    for g in groups:
        suffix = f"  (含 {g['descendants']} 个后代)" if g["descendants"] else ""
        out.append(f"  - {g['root']}{suffix}")
    if orphan_total > len(groups):
        out.append(f"  ℹ️ 已按同源折叠:{orphan_total} 页 → {len(groups)} 组根因")
    out.append("")

    out.append("---")
    out.append(f"**漂移合计 {c['drift_total']} 条**")
    if c["drift_total"] == 0:
        out.append("")
        out.append("表 ↔ 笔记 ↔ 物理 三方一致。")
    return "\n".join(out)


# ---------------------------------------------------------------- CLI

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="判定总表 ↔ vault 笔记 ↔ 物理 三方漂移检测(只读)")
    p.add_argument("--table", default=str(default_table_path()), help="判定总表路径")
    p.add_argument(
        "--vault-root",
        default="",
        help="vault `01-工程维护/` 路径(默认由表路径推导)",
    )
    p.add_argument("--format", choices=["report", "json"], default="report")
    p.add_argument("--output-dir", default="", help="若非空,报告写入该目录")
    p.add_argument("--no-physical", action="store_true", help="跳过物理路径存在性检查")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    table_path = Path(args.table).expanduser()
    if not table_path.is_file():
        print(f"[check_drift] 表不存在: {table_path}", file=sys.stderr)
        return 1

    vault_root = (
        Path(args.vault_root).expanduser()
        if args.vault_root
        else table_path.parent
    )
    if not vault_root.is_dir():
        print(f"[check_drift] vault 目录不存在: {vault_root}", file=sys.stderr)
        return 1

    report = check(table_path, vault_root, physical_check=not args.no_physical)

    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render(report))

    if args.output_dir:
        out = Path(args.output_dir).expanduser()
        out.mkdir(parents=True, exist_ok=True)
        (out / "drift-report.md").write_text(render(report), encoding="utf-8")
        (out / "drift-report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"[check_drift] 已写入 {out}/drift-report.{{md,json}}", file=sys.stderr)

    return 0 if report["counts"]["drift_total"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
