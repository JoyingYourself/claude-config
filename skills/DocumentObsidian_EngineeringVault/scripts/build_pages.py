#!/usr/bin/env python3
"""按《笔记特征规格》§3 生成工程型档案页(物理项目 → vault 笔记)。

**核心:全文件按真实层级 1:1 映射**;数据/产物/缓存/备份不建页,只在父页登记一句。

用法:
    # 先干跑,看会建什么(不写盘)
    python3 scripts/build_pages.py --source <物理根> --target <vault目标> --name <项目名> --dry-run

    # 真跑
    python3 scripts/build_pages.py --source <物理根> --target <vault目标> --name <项目名> --output-dir reports

退出码:
    0 = 成功(含 dry-run)
    1 = 源/目标不可用
    2 = 有文件因异常被跳过(见报告)
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
import urllib.parse
from pathlib import Path

import open_uri as _ou  # ★ §2.4.2 唯一实现,勿另写

# ---------------------------------------------------------------- 规格常量

# §3.2 ✅ 建页
PAGE_EXTS = {
    ".py", ".ts", ".js", ".sh", ".sql",
    ".json", ".toml", ".yaml", ".yml", ".ini", ".cfg",
    ".md", ".txt", ".rst",
}
# 点文件里少数有意义的(§3.2 配置)
# 点文件里"值得建页"的白名单。
# ⚠️ 2026-09-20 用户裁定: `.gitignore` **移出** —— 它是「关于项目的元信息」(定义什么算项目架构),
#    **而非项目内容**;且各项目内容高度雷同、信息量趋近于零。
#    (改此处的连带效果: 体检的「疑似缺页」自动归零,无需补丁)
PAGE_DOTFILES = {".gitattributes", ".editorconfig", ".env.example"}

# §3.2 ❌ 不建页(目录级)
WALK_DOT_DIRS = {".claude"}   # 配置目录,须映射(§3.2 "配置"建页)
SKIP_DIRS = {
    "__pycache__", ".git", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    "node_modules", "output", "charts", "_archive", ".venv", "venv",
    "reports", "dist", "build", ".audit_reports", ".hex-skills",
    # §3.2b 第三方上游内容(用户 2026-09-18 裁定 A):依赖副本整体跳过
    "vendor", "site-packages", "bower_components",
    # 2026-10-20: 凭据目录 / 部署项目审计路径 / Codex 配置不建页
    "secrets", "Audit Concentration", ".codex",
}

# §3.2b 第三方上游仓库:目录根**同时**存在 LICENSE/COPYING 与下列清单文件之一
# ⇒ 判为外部项目副本(上游库 / 模板仓库),整目录跳过,仅在父页登记一句。
# 依据:feishu/core/vendor(CrewAI/docs··dashy/holaOS/routa 等 7000+ 页误建事故)。
REPO_MANIFESTS = {
    "pyproject.toml", "package.json", "Cargo.toml", "uv.lock", "bun.lock",
    "go.mod", "setup.py", "composer.json", "Gemfile", "pom.xml",
}


def is_third_party_repo(d: Path) -> bool:
    """§3.2b:该子目录是否为一个完整的外部仓库副本。"""
    try:
        names = {p.name for p in d.iterdir()}
    except OSError:
        return False
    has_license = any(n.upper().startswith(("LICENSE", "COPYING", "NOTICE")) for n in names)
    return has_license and bool(names & REPO_MANIFESTS)


# §3.2b ①b 运行环境标志物:`python` / `python3` / `python3.11`(不含 python_wrapper.sh 之类)
PY_EXE_RE = re.compile(r"^python(\d+(\.\d+)*)?$")


def is_env_dir(d: Path) -> bool:
    """§3.2b ①b:该子目录是否为 Python 运行环境(依赖副本)。

    ★ **按标志物判定,不按目录名** —— 目录叫 `envs/` 也可能是普通业务目录。
    依据:`PaperDigest/envs/mineru`(conda 环境)曾贡献 **928 页**误建。
    """
    try:
        names = {p.name for p in d.iterdir()}
    except OSError:
        return False
    if "pyvenv.cfg" in names:                        # venv / virtualenv
        return True
    if "conda-meta" in names:                        # conda / mamba
        return True
    # 兜底(仅当 bin/ 与 lib/ 并存才探,避免每个目录都多两次 iterdir):
    #   bin/python[3[.x]] 且 lib/python3.x 为**目录** ⇒ virtualenv 布局
    if not {"bin", "lib"} <= names:
        return False
    if not any(PY_EXE_RE.match(n) for n in _names_of(d / "bin")):
        return False
    return any(PY_EXE_RE.match(p.name) and p.is_dir() for p in _children_of(d / "lib"))


def _names_of(d: Path) -> set[str]:
    try:
        return {p.name for p in d.iterdir()}
    except OSError:
        return set()


def _children_of(d: Path) -> list[Path]:
    try:
        return list(d.iterdir())
    except OSError:
        return []


# §3.2 ❌ 不建页(文件级,按扩展名 → 归入"数据/产物")
SKIP_SUFFIXES = {
    ".xls", ".xlsx", ".csv", ".duckdb", ".parquet", ".pkl", ".db", ".sqlite",
    ".zip", ".tar", ".gz", ".bak", ".log", ".lock",
    ".html", ".pdf",
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp",
    ".DS_Store",
}
# §3.2 点名的开发审计文件
SKIP_NAMES = {"ARCHITECTURE_AUDIT.md", "AGENTS.MD"}
# ★ 用户 2026-09-18:「ARCHITECTURE_AUDIT.md 为审计产物,不进入档案。**任何** ARCHITECTURE_AUDIT.md 都不进」
#   ⇒ 按**前缀**匹配,覆盖 ARCHITECTURE_AUDIT_v2.md / ARCHITECTURE_AUDIT_20260901.md 等变体。
SKIP_NAME_PREFIXES = ("ARCHITECTURE_AUDIT", "审计报告", "审计文档")
# ★ 2026-10-20: 凭据文件不建页 —— 宁可漏映射,也不把密钥镜像进 vault。
SECRET_NAMES = {
    "token.txt", "token", "api_key.txt", "api_key.json", "api_keys.json",
    "credentials.json", ".env", "id_rsa", "id_ed25519",
}
SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}


def is_skip_name(name: str) -> bool:
    """§3.2:是否为「不建页」点名单里的文件名(含前缀变体 + 凭据文件)。"""
    up = name.upper()
    if up in SKIP_NAMES or up.startswith(SKIP_NAME_PREFIXES):
        return True
    low = name.lower()
    if low in SECRET_NAMES:
        return True
    if any(low.endswith(s) for s in SECRET_SUFFIXES):
        return True
    if low.startswith(".env") and not low.endswith(
        (".example", ".sample", ".template")
    ):
        return True
    if low.startswith(("id_rsa", "id_ed25519")):
        return True
    if any(m in low for m in ("secret", "_key.txt", "_keys.json")):
        return True
    if "含" in low and "key" in low:          # 中文审计/分发表,如「含5把Key」
        return True
    return False

# §3.4 打开方式
CMD_EDITOR = "wyoeow48fx"   # .md / .json / 配置
CMD_SCRIPT = "z6gt9ppm3p"   # .py / .sh / .js
SCRIPT_EXTS = {".py", ".sh", ".js", ".ts", ".sql"}

VAULT = "vault_JoyingYourself"
MIRROR_FENCE = "```EmbedRelativeTo"


# ---------------------------------------------------------------- 工具

def cmd_for(name: str) -> str:
    # ★ 2026-09-18 加固:统一走 open_uri 模块(§2.4.2 唯一口径),本处不再自带逻辑
    return _ou.cmd_for(name)


def label_for(name: str) -> str:
    return "🧰 Spyder 打开脚本" if cmd_for(name) == CMD_SCRIPT else "✏️ 打开原件"


def open_uri(src: Path) -> str:
    """★ 2026-09-18 加固:委托 open_uri 模块 —— **全编码**,与生成器/手册/样板同口径(§2.4.2)。"""
    return _ou.open_uri(str(src), VAULT)


def extract_function_line(src: Path) -> str:
    """实测「功能句」—— docstring / 头注释 / 内容首句。**禁编造**;取不到就留空。"""
    try:
        text = src.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""

    if src.suffix.lower() == ".py":
        # ★ 2026-10-20 加固:支持 raw/unicode 前缀(`r"""` / `R'''`),此前只认裸 `"""`,
        #   导致 DuckDB_QueryTrans 7 页把 `import hashlib ...` 当成了功能句。
        m = re.search(
            r'^\s*(?:[rRuU]{0,2})?(?:"""|\'\'\')\s*(.+?)\s*(?:"""|\'\'\')',
            text, re.S | re.M,
        )
        if m:
            return " ".join(m.group(1).split())[:120]
        # 无 docstring 的 .py:按规格「取不到就留空」,绝不退化成 import/def/pass。
        return ""
    if src.suffix.lower() in {".sh", ".js", ".ts", ".sql"}:
        for line in text.splitlines():
            s = line.strip()
            if s.startswith("#") and not s.startswith("#!"):
                return s.lstrip("# ").split("用法")[0].strip()[:120]

    # ★ 2026-09-18 加固:结构化配置(.json/.toml/.yaml…)首行是 `{` / `[` / `key:`,
    #   不是「功能描述」⇒ **不取,留空**(规格 §3.3② 禁编造「取不到就留空」)。
    #   依据:全库 237 页曾被渲染成 `> **功能**:{`。
    if src.suffix.lower() in {".json", ".toml", ".yaml", ".yml", ".ini", ".cfg"}:
        return ""

    for line in text.splitlines():
        s = line.strip().lstrip("# ").strip()
        if not s or s.startswith(("---", ">", "|", "```", "[", "#")):
            continue
        if s in ("{", "}", "[", "]", "(", ")", '"'):      # 结构化符号兜底
            continue
        # ★ 2026-10-20 加固:代码行不是「功能描述」——无 docstring 的 .py 不应把
        #   `import xxx` / `def xxx` 当成功能句(规格 §3.3②:取不到就留空)。
        if re.match(
            r"^(?:import|from|def|class|try|except|finally|return|if|elif|else|"
            r"for|while|with|@)\b",
            s,
        ):
            continue
        return s[:120]
    return ""


def is_pageable(p: Path, only_md: bool = False) -> bool:
    if only_md:
        return (p.name.endswith(".md") and not p.name.startswith(".")
                and not is_skip_name(p.name))
    if is_skip_name(p.name):
        return False
    if p.name.startswith(".") and p.name not in PAGE_DOTFILES:
        return False
    if p.suffix.lower() in SKIP_SUFFIXES:
        return False
    return p.suffix.lower() in PAGE_EXTS or p.name in PAGE_DOTFILES


def page_name(src: Path) -> str:
    """物理文件 → 页名。`.md` 同名;非 md 加 `.md`(§3.1③)。"""
    return src.name if src.suffix.lower() == ".md" else src.name + ".md"


# ---------------------------------------------------------------- 渲染

def render_folder_page(project: str, tree: str, readme: Path, skipped: list[str]) -> str:
    """folder-note 页 = 该级 README.md 的镜像(§3.3①)。"""
    title = project if tree == "" else Path(tree).name
    out = [
        "---",
        "type: file-mirror",
        f"source: {project}(物理)",
        "---",
        "",
        f"# {title} — README.md",
        "",
        f"- 原件路径:`{readme}`",
        f"- [打开原件]({open_uri(readme)})",
        "",
    ]
    if skipped:
        items = sorted(skipped)
        shown = "、".join(f"`{s}`" for s in items[:12])
        more = f" 等 **{len(items)}** 项" if len(items) > 12 else ""
        out += [f"> **数据产物**(不建页):{shown}{more}", ""]
    out += ["## 原件镜像", "", MIRROR_FENCE, str(readme), "```", ""]
    return "\n".join(out)


def render_file_page(project: str, src: Path) -> str:
    """普通文件页(§3.3②)。"""
    fn = extract_function_line(src)
    body = [f"# {src.name}", ""]
    if fn:
        body += [f"> **功能**:{fn}", ""]
    body += [
        f"- 原件路径:`{src}`",
        f"- [{label_for(src.name)}]({open_uri(src)})",
        "",
        "## 原件镜像",
        "",
        MIRROR_FENCE,
        str(src),
        "```",
        "",
    ]
    return "\n".join(["---", "type: file-mirror", "---", ""] + body)


# ---------------------------------------------------------------- .gitignore(建页范围的单一真相)

def load_gitignore(root: Path) -> list[tuple[str, bool]]:
    """读 `<root>/.gitignore` → `[(pattern, negated)]`。

    ★ 2026-09-20 用户裁定:「**`.gitignore` 是"什么算项目架构"的单一真相**」——
      建页范围应与 git 跟踪范围一致,否则会出现「git 排除了、档案却要建页」的分叉。
      (实测病例: WeeklyStreaming 的 `io/` 在 .gitignore 里被排除,`build_pages` 却仍计划
       为它建 1101 页 ⇒ 体检报 1101 个"疑似缺页"的假阳性。)
    ⚠️ 只实现工程维护生成的那类**简单规则**(目录/文件/通配/取反),
      **不**实现完整 gitignore 语义(如 `**`、字符类)。够用即可,复杂规则请扩展此处。
    """
    gi = root / ".gitignore"
    rules: list[tuple[str, bool]] = []
    if not gi.is_file():
        return rules
    try:
        # ★ 加固(2026-09-20): 用 utf-8-sig —— 若 .gitignore 带 BOM,utf-8 会把 \ufeff
        #   留在**首行**里,导致第一条规则永远匹配不上(静默失效,最难查的那种)
        text = gi.read_text(encoding="utf-8-sig", errors="ignore")
    except (OSError, UnicodeError):
        return rules
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        neg = line.startswith("!")
        if neg:
            line = line[1:].strip()
        if line:
            rules.append((line, neg))
    return rules


def gi_ignored(rel: str, name: str, rules: list[tuple[str, bool]]) -> bool:
    """`rel` = 相对项目根的 POSIX 路径;`name` = 末段名。取反规则按**后出现者优先**。"""
    hit = False
    for pat, neg in rules:
        p = pat.rstrip("/")
        if not p:
            continue
        # ★ 加固(2026-09-20): git 的 `/foo` 表示**锚定项目根**。
        #   原实现不剥前导 `/`,于是 `rel == "/foo"` 永假 ⇒ 该规则**静默失效**。
        anchored = p.startswith("/")
        if anchored:
            p = p.lstrip("/")
            if not p:
                continue
        try:
            if anchored or "/" in p:
                m = rel == p or rel.startswith(p + "/") or fnmatch.fnmatch(rel, p)
            else:
                m = name == p or fnmatch.fnmatch(name, p) or rel.startswith(p + "/")
        except Exception:  # noqa: BLE001  畸形模式不该让整个建档崩掉
            continue
        if m:
            hit = not neg
    return hit


def gi_ignored_multi(rel: str, name: str, scopes: list[tuple[str, list[tuple[str, bool]]]]) -> bool:
    """**逐级** .gitignore 匹配(2026-09-20 加固)。

    git 支持每一级目录各有一份 `.gitignore`,其模式**相对该目录**解释。
    加固前只读**根级** ⇒ 子目录里的 .gitignore 被完全忽略(静默失效)。

    `scopes` = `[(base_rel, rules)]`,`base_rel` 为 `""` 表示根。
    取**最先命中**者(浅→深遍历) —— git 的完整语义还有"深层覆盖浅层"的取反规则,
    本实现不追求完全等价(工程维护生成的都是根级 .gitignore,够用即可)。
    """
    for base, rules in scopes:
        if not rules:
            continue
        if base and not (rel == base or rel.startswith(base + "/")):
            continue                       # 该层规则不适用于这条路径
        sub_rel = rel[len(base) + 1:] if base else rel
        if gi_ignored(sub_rel, name, rules):
            return True
    return False


# ---------------------------------------------------------------- 主逻辑

def plan(source: Path, target: Path, project: str, exclude: set[str] | None = None,
         only_md: bool = False) -> dict:
    """扫描物理树 → 产出「要建哪些页」的计划(不写盘)。"""
    exclude = exclude or set()
    # ★ 建页范围 = git 跟踪范围(见 load_gitignore 的说明)
    gi_rules = load_gitignore(source)
    pages: list[dict] = []
    skipped_notes: dict[str, list[str]] = {}
    child_dirs: dict[str, list[str]] = {}     # tree → [子目录名]
    blockers: list[str] = []

    def note_skip(parent_tree: str, name: str, is_dir: bool = False) -> None:
        """在父页登记一句「不建页」。**目录**带尾 `/`,**文件**不带。"""
        if is_dir and name and not name.endswith("/"):
            name += "/"
        skipped_notes.setdefault(parent_tree, []).append(name)

    def walk(d: Path, tree: str, scopes: list[tuple[str, list[tuple[str, bool]]]]) -> None:
        """tree = 相对物理根的目录路径('' = 项目根)。

        `scopes` = 从根到当前的各级 .gitignore(见 gi_ignored_multi)。
        """
        _local = load_gitignore(d)
        if _local:
            scopes = scopes + [(tree, _local)]
        try:
            entries = sorted(d.iterdir(), key=lambda p: (p.is_file(), p.name))
        except OSError as e:
            blockers.append(f"{d}: {e}")
            return

        readme = d / "README.md"
        if readme.is_file():
            # §3.1⑦ folder 页必须与文件夹**同级**:
            #   项目根 → <target>/<项目>.md(与 <target>/<项目>/ 并列)
            #   子目录 → <target>/<项目>/<子树>.md(与 <target>/<项目>/<子树>/ 并列)
            rel_page = f"{project}.md" if tree == "" else f"{project}/{tree}.md"
            pages.append({
                "kind": "folder",
                "vault": str(target / rel_page),
                "src": str(readme),
                "tree": tree,
            })

        for e in entries:
            if e.is_dir():
                _rel = f"{tree}/{e.name}" if tree else e.name
                if (e.name in SKIP_DIRS or e.name in exclude
                        or gi_ignored_multi(_rel, e.name, scopes)  # ★ 与 .gitignore 对齐(逐级)
                        or e.is_symlink()                      # §3.2b 符号链接不跟随
                        or is_third_party_repo(e)              # §3.2b 第三方上游仓库
                        or is_env_dir(e)                       # §3.2b 虚拟环境/conda 环境
                        or e.suffix.lower() == ".app"          # macOS 应用包
                        or (e.name.startswith(".") and e.name not in WALK_DOT_DIRS)):
                    note_skip(tree, e.name, is_dir=True)
                    continue
                child_dirs.setdefault(tree, []).append(e.name)
                walk(e, f"{tree}/{e.name}" if tree else e.name, scopes)
            else:
                if e.name == "README.md":
                    continue
                _rel = f"{tree}/{e.name}" if tree else e.name
                if gi_ignored_multi(_rel, e.name, scopes):           # ★ 与 .gitignore 对齐(逐级)
                    note_skip(tree, e.name)
                    continue
                if not is_pageable(e, only_md):
                    note_skip(tree, e.name)
                    continue
                rel = f"{project}/{tree}" if tree else project
                pages.append({
                    "kind": "file",
                    "vault": str(target / rel / page_name(e)),
                    "src": str(e),
                    "tree": tree,
                })

    walk(source, "", [("", gi_rules)] if gi_rules else [])

    # 「产出 0 页的子目录」= 纯数据目录 —— 在所属父页登记(§3.2:仅在父页登记一句)
    trees_with_pages = {pg["tree"] for pg in pages}
    for tree, kids in child_dirs.items():
        for kid in kids:
            prefix = f"{tree}/{kid}" if tree else kid
            if not any(t == prefix or t.startswith(prefix + "/") for t in trees_with_pages):
                note_skip(tree, kid, is_dir=True)

    return {"pages": pages, "skipped": skipped_notes, "blockers": blockers}


def find_stale(target: Path, project: str, planned: set[str],
               exclude: set[str] | None = None) -> list[str]:
    """本项目树位下**未在本轮计划内**的既有页 —— 规则变更后的残留。

    ★ **只报告,不删除**(红线:删 vault 页须用户逐条批准)。
    check_drift.py 查不到这类页:它们仍在合法档案位内,只是不该存在。

    ⚠️ `exclude` 里的子目录**不算残留** —— 它们有**自己的档案位**(独立表行),
    由各自的 build 负责;父树扫描把它们报成 stale 是误报。
    """
    exclude = exclude or set()
    roots = [target / project]
    stale: list[str] = []
    for r in roots:
        if r.is_dir():
            for p in r.rglob("*.md"):
                rel = p.relative_to(r)
                # 被排除的子项目有两种落点:① 目录 `<sub>/…` ② folder-note 同级页 `<sub>.md`
                if rel.parts:
                    head = rel.parts[0]
                    if head.endswith(".md"):
                        head = head[:-3]
                    if head in exclude:
                        continue
                if str(p) not in planned:
                    stale.append(str(p))
    sidecar = target / f"{project}.md"
    if sidecar.exists() and str(sidecar) not in planned:
        stale.append(str(sidecar))
    return sorted(stale)


def build(source: Path, target: Path, project: str, dry_run: bool,
          exclude: set[str] | None = None, only_md: bool = False) -> dict:
    pl = plan(source, target, project, exclude, only_md)
    written, errors = [], []

    for pg in pl["pages"]:
        dest = Path(pg["vault"])
        if pg["kind"] == "folder":
            content = render_folder_page(project, pg["tree"], Path(pg["src"]),
                                         sorted(pl["skipped"].get(pg["tree"], [])))
        else:
            content = render_file_page(project, Path(pg["src"]))
        if dry_run:
            written.append(pg["vault"])
            continue
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(content, encoding="utf-8")
            written.append(pg["vault"])
        except OSError as e:
            errors.append(f"{dest}: {e}")

    planned = {pg["vault"] for pg in pl["pages"]}
    return {
        "source": str(source), "target": str(target), "project": project,
        "dry_run": dry_run,
        "planned": len(pl["pages"]),
        "written": len(written),
        "pages": written,
        "errors": errors + pl["blockers"],
        "skipped_total": sum(len(v) for v in pl["skipped"].values()),
        "stale": [] if dry_run else find_stale(Path(target), project, planned, exclude),
    }


# ---------------------------------------------------------------- CLI

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="按规格 §3 生成工程型档案页(1:1 映射)")
    p.add_argument("--source", required=True, help="物理项目根(绝对路径或 ~/…)")
    p.add_argument("--target", required=True, help="vault 目标目录(如 …/01-工程维护/中邮金市/服务器部署)")
    p.add_argument("--name", required=True,
                   help="folder-note 基名 —— ★ 必须取 Path(档案位).name,勿取项目名")
    p.add_argument("--archival", default="",
                   help="判定表「档案位」列原文(如 AgentFiles/feishu);给出则校验 --name 与树位")
    p.add_argument("--exclude", default="", help="逗号分隔的目录名,跳过(留给别的节点)")
    p.add_argument("--only-md", action="store_true", help="只映射 .md(记录型 §2.3)")
    p.add_argument("--dry-run", action="store_true", help="只列计划,不写盘")
    p.add_argument("--output-dir", default="", help="若非空,计划/结果写入该目录")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    source, target = Path(args.source).expanduser(), Path(args.target).expanduser()
    if not source.is_dir():
        print(f"[build_pages] 源目录不存在: {source}", file=sys.stderr)
        return 1

    # ★ 树位护栏:--name 必须取**档案位末段**(§2.1⑦),不取项目名。
    #   依据:feishu 用项目名「feishu 飞书平台」当基名,整棵子树变孤儿(122 页)。
    if args.archival:
        arch = Path(args.archival)
        if arch.name != args.name:
            print(f"[build_pages] ❌ --name「{args.name}」≠ 档案位末段「{arch.name}」", file=sys.stderr)
            print("  --name 一律取 Path(档案位).name(树位以档案位列为准),不要用项目名。",
                  file=sys.stderr)
            return 1
        if len(arch.parts) >= 2 and arch.parent.name != target.name:
            print(f"[build_pages] ❌ 档案位父段「{arch.parent.name}」≠ --target 末段「{target.name}」",
                  file=sys.stderr)
            return 1

    excl = {x.strip() for x in args.exclude.split(",") if x.strip()}
    rep = build(source, target, args.name, args.dry_run, excl, args.only_md)
    mode = "DRY-RUN" if args.dry_run else "已写入"
    print(f"[build_pages] {mode} {rep['written']}/{rep['planned']} 页"
          f" · 跳过(不建页) {rep['skipped_total']} 项")
    for e in rep["errors"]:
        print(f"  ⚠️ {e}", file=sys.stderr)
    if rep.get("stale"):
        print(f"  ⚠️ 残留页 {len(rep['stale'])} 个(规则变更后不该存在;★ 不自行删,列给用户裁定):",
              file=sys.stderr)
        for s in rep["stale"]:
            print(f"       {s}", file=sys.stderr)

    if args.output_dir:
        out = Path(args.output_dir).expanduser()
        out.mkdir(parents=True, exist_ok=True)
        (out / f"build-{args.name}.json").write_text(
            json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")

    return 0 if not rep["errors"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
