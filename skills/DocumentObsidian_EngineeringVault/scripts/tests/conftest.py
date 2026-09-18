"""Skill 级测试夹具。

测试**不依赖真实 vault**(判定表会被用户持续修改,拿它做断言会 flaky)。
一律用 tmp_path 造合成表 + 合成 vault 目录。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]


def _load(module_name: str, filename: str):
    """按文件路径加载脚本为模块。"""
    path = SCRIPTS_DIR / filename
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"无法加载 {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def rt():
    """read_table 模块。"""
    return _load("eng_vault_read_table", "read_table.py")


@pytest.fixture(scope="session")
def cd():
    """check_drift 模块(内部会 import read_table)。"""
    # 保证 read_table 可被 check_drift 的 sys.path.insert 找到
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    return _load("eng_vault_check_drift", "check_drift.py")


# 合成判定表:4 段,覆盖「声明相符 / 声明不符」「编号连续 / 断号」
# 以及 6 型全谱 + 是/否 两种取值。
SAMPLE_TABLE = """\
# 项目判定总表(测试夹具)

## W1 · Alpha

> 物理根:`~/alpha/` · **3 项**

| # | 项目 | 是否项目 | 类型 | 档案位 | 物理路径 |
|---|------|---------|------|--------|----------|
| 1 | proj-one | 是 | 工程型 | Alpha/proj-one | ~/alpha/proj-one |
| 2 | └ sub-mod | 否 | — | — | ~/alpha/proj-one/sub-mod |
| 3 | 研究甲 | 是 | 研究型 | Alpha/research-a | ~/alpha/research-a |

## W2 · Beta

> 物理根:`~/beta/` · **3 项**

| # | 项目 | 是否项目 | 类型 | 档案位 | 物理路径 |
|---|------|---------|------|--------|----------|
| 1 | 数据乙 | 是 | 数据型 | — | ~/beta/data-b |
| 2 | 策略丙 | 是 | 策略型 | Beta/strategy-c | ~/beta/strategy-c |
| 3 | 记录丁 | 是 | 记录型 | 总结/record-d | ~/beta/record-d |

## W3 · Gamma(故意声明不符:写 5 项但只有 1 行)

> 物理根:`~/gamma/` · **5 项**

| # | 项目 | 是否项目 | 类型 | 档案位 | 物理路径 |
|---|------|---------|------|--------|----------|
| 1 | 配置戊 | 是 | Claude-config | Gamma/ClaudeConfig | ~/gamma/{CLAUDE.md, .claude/} |
"""

# 故意编号断号的版本(W1 只有 1,3)
SAMPLE_TABLE_GAP = """\
## W1 · Alpha

> 物理根:`~/alpha/` · **2 项**

| # | 项目 | 是否项目 | 类型 | 档案位 | 物理路径 |
|---|------|---------|------|--------|----------|
| 1 | proj-one | 是 | 工程型 | Alpha/proj-one | ~/alpha/proj-one |
| 3 | proj-two | 是 | 工程型 | Alpha/proj-two | ~/alpha/proj-two |
"""

# 故意违反内部一致性(否行却填了类型)
SAMPLE_TABLE_INCONSISTENT = """\
## W1 · Alpha

> 物理根:`~/alpha/` · **1 项**

| # | 项目 | 是否项目 | 类型 | 档案位 | 物理路径 |
|---|------|---------|------|--------|----------|
| 1 | bad-row | 否 | 工程型 | Alpha/bad-row | ~/alpha/bad-row |
"""


@pytest.fixture
def sample_table(tmp_path: Path) -> Path:
    p = tmp_path / "00-项目判定总表.md"
    p.write_text(SAMPLE_TABLE, encoding="utf-8")
    return p


@pytest.fixture
def gap_table(tmp_path: Path) -> Path:
    p = tmp_path / "gap.md"
    p.write_text(SAMPLE_TABLE_GAP, encoding="utf-8")
    return p


@pytest.fixture
def inconsistent_table(tmp_path: Path) -> Path:
    p = tmp_path / "inconsistent.md"
    p.write_text(SAMPLE_TABLE_INCONSISTENT, encoding="utf-8")
    return p
