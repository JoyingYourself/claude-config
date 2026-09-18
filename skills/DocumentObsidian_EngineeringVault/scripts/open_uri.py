#!/usr/bin/env python3
"""★「打开链接」组件的**唯一实现**(2026-09-18 加固)。

**为什么存在**:此前 `build_pages.py`(工程型)与 `build_research_pages.py`(研究型)
**各写各的** `open_uri()`,一个半编码一个全编码 ⇒ 实测造成 5 页同文件内混排。
⇒ 抽成本模块,**两边 import 同一份**,物理上不可能再分裂。

规格依据:`任务01-笔记特征规格.md` §2.4.2(唯一权威)。
"""
from __future__ import annotations

import urllib.parse

VAULT = "vault_JoyingYourself"

# §2.4.2:命令 id
CMD_SCRIPT = "z6gt9ppm3p"   # .py/.sh/.js/.ts/.sql → Spyder
CMD_BROWSER = "q429vj69iu"  # .html 报告 → 系统默认程序(浏览器)
CMD_EDITOR = "wyoeow48fx"   # 其余(.md/.json/配置)

SCRIPT_EXTS = {".py", ".sh", ".js", ".ts", ".sql"}


def cmd_for(name: str) -> str:
    """按文件名后缀选命令 id(§2.4.2)。"""
    suf = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if suf in SCRIPT_EXTS:
        return CMD_SCRIPT
    if suf == ".html":
        return CMD_BROWSER
    return CMD_EDITOR


def open_uri(path: str, vault: str = VAULT) -> str:
    """★ **全编码**(`safe=""`,`/` → `%2F`)—— §2.4.2 唯一口径。"""
    quoted = urllib.parse.quote(str(path), safe="")
    return (f"obsidian://shell-commands/?vault={vault}"
            f"&execute={cmd_for(str(path))}&_asset_path={quoted}")
