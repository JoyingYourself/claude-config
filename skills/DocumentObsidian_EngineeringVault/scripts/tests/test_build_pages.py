"""build_pages 排除规则测试 —— §3.2 不建页 / §3.2b 第三方上游内容。

重点回归:PaperDigest/envs/mineru(conda 环境)曾贡献 928 页误建。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def bp():
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    path = SCRIPTS_DIR / "build_pages.py"
    spec = importlib.util.spec_from_file_location("eng_vault_build_pages", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# ------------------------------------------------------------ is_env_dir

def test_is_env_dir_conda(bp, tmp_path: Path):
    """conda 环境:根有 conda-meta/。"""
    d = tmp_path / "mineru"
    (d / "conda-meta").mkdir(parents=True)
    assert bp.is_env_dir(d) is True


def test_is_env_dir_venv_pyvenv_cfg(bp, tmp_path: Path):
    """venv:根有 pyvenv.cfg。"""
    d = tmp_path / "venv_x"
    d.mkdir()
    (d / "pyvenv.cfg").write_text("home = /usr/bin\n", encoding="utf-8")
    assert bp.is_env_dir(d) is True


def test_is_env_dir_virtualenv_layout(bp, tmp_path: Path):
    """virtualenv 兜底:bin/python3 + lib/python3.x/。"""
    d = tmp_path / "v"
    (d / "bin").mkdir(parents=True)
    (d / "bin" / "python3").write_text("", encoding="utf-8")
    (d / "lib" / "python3.11").mkdir(parents=True)
    assert bp.is_env_dir(d) is True


def test_is_env_dir_plain_dir_is_false(bp, tmp_path: Path):
    """普通业务目录不误伤 —— 目录名叫 envs 但无标志物 ⇒ 不算环境。"""
    d = tmp_path / "envs"
    d.mkdir()
    (d / "config.yaml").write_text("a: 1\n", encoding="utf-8")
    assert bp.is_env_dir(d) is False


def test_is_env_dir_missing_dir(bp, tmp_path: Path):
    assert bp.is_env_dir(tmp_path / "nope") is False


def test_is_env_dir_bin_python_wrapper_is_not_env(bp, tmp_path: Path):
    """bin/python_wrapper.sh 不是解释器 —— 正则须精确匹配 python[3[.x]]。"""
    d = tmp_path / "proj"
    (d / "bin").mkdir(parents=True)
    (d / "bin" / "python_wrapper.sh").write_text("", encoding="utf-8")
    (d / "lib" / "python3.11").mkdir(parents=True)
    assert bp.is_env_dir(d) is False


def test_is_env_dir_lib_python3_file_is_not_env(bp, tmp_path: Path):
    """lib/python3.11 是**文件**不是目录 ⇒ 不算环境布局。"""
    d = tmp_path / "proj"
    (d / "bin").mkdir(parents=True)
    (d / "bin" / "python3").write_text("", encoding="utf-8")
    (d / "lib").mkdir()
    (d / "lib" / "python3.11").write_text("", encoding="utf-8")
    assert bp.is_env_dir(d) is False


def test_is_env_dir_bin_without_lib_short_circuits(bp, tmp_path: Path):
    """只有 bin/ 无 lib/ ⇒ 直接 False(不额外探目录)。"""
    d = tmp_path / "proj"
    (d / "bin").mkdir(parents=True)
    (d / "bin" / "python3").write_text("", encoding="utf-8")
    assert bp.is_env_dir(d) is False


# ------------------------------------------------------------ only_md(记录型)

def test_only_md_skips_dotfiles_and_audit(bp, tmp_path: Path):
    (tmp_path / "a.md").write_text("x", encoding="utf-8")
    (tmp_path / ".hidden.md").write_text("x", encoding="utf-8")
    (tmp_path / "ARCHITECTURE_AUDIT.md").write_text("x", encoding="utf-8")
    (tmp_path / "b.py").write_text("x", encoding="utf-8")
    assert bp.is_pageable(tmp_path / "a.md", only_md=True) is True
    assert bp.is_pageable(tmp_path / ".hidden.md", only_md=True) is False
    assert bp.is_pageable(tmp_path / "ARCHITECTURE_AUDIT.md", only_md=True) is False
    assert bp.is_pageable(tmp_path / "b.py", only_md=True) is False


# ------------------------------------------------------------ note_skip 尾斜杠

def test_note_skip_dir_gets_slash_file_does_not(bp, tmp_path: Path):
    src = _fake_project(tmp_path / "proj3")
    (src / "note.txt.xyz").write_text("x", encoding="utf-8")   # 不可建页的**文件**
    pl = bp.plan(src, tmp_path / "vault", "proj3")
    noted = pl["skipped"].get("", [])
    assert "envs/" in noted, "目录须带尾斜杠"
    assert "note.txt.xyz" in noted, "文件不得带尾斜杠"
    assert not any(n.endswith("/") for n in noted if "." in n.rstrip("/")), "文件名不该被加上 /"


# ------------------------------------------------------------ --archival 树位护栏

def test_cli_archival_name_mismatch_exits_1(bp, tmp_path: Path, capsys):
    src = _fake_project(tmp_path / "proj4")
    rc = bp.main(["--source", str(src), "--target", str(tmp_path / "v"),
                  "--name", "feishu 飞书平台", "--archival", "AgentFiles/feishu",
                  "--dry-run"])
    assert rc == 1
    assert "档案位末段" in capsys.readouterr().err


def test_cli_archival_parent_mismatch_exits_1(bp, tmp_path: Path, capsys):
    src = _fake_project(tmp_path / "proj5")
    rc = bp.main(["--source", str(src), "--target", str(tmp_path / "AgentFiles"),
                  "--name", "feishu", "--archival", "OtherTree/feishu", "--dry-run"])
    assert rc == 1
    assert "≠ --target 末段" in capsys.readouterr().err


def test_cli_archival_match_passes(bp, tmp_path: Path):
    src = _fake_project(tmp_path / "proj6")
    rc = bp.main(["--source", str(src), "--target", str(tmp_path / "AgentFiles"),
                  "--name", "feishu", "--archival", "AgentFiles/feishu", "--dry-run"])
    assert rc == 0


def test_cli_archival_single_segment_passes(bp, tmp_path: Path):
    """单段档案位(W6#1 `ClaudeConfig`)⇒ 只校 name,不校父段。"""
    src = _fake_project(tmp_path / "proj7")
    rc = bp.main(["--source", str(src), "--target", str(tmp_path),
                  "--name", "ClaudeConfig", "--archival", "ClaudeConfig", "--dry-run"])
    assert rc == 0


# ------------------------------------------------------------ is_third_party_repo

def test_is_third_party_repo_license_plus_manifest(bp, tmp_path: Path):
    d = tmp_path / "vendor_lib"
    d.mkdir()
    (d / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (d / "package.json").write_text("{}\n", encoding="utf-8")
    assert bp.is_third_party_repo(d) is True


def test_is_third_party_repo_license_only_is_false(bp, tmp_path: Path):
    """只有 LICENSE、无清单 ⇒ 判不出是外部仓库,不跳过。"""
    d = tmp_path / "own_proj"
    d.mkdir()
    (d / "LICENSE").write_text("MIT\n", encoding="utf-8")
    assert bp.is_third_party_repo(d) is False


# ------------------------------------------------------------ plan() 集成

def _fake_project(root: Path):
    """造一个含环境目录 / vendor / 符号链接 / 正常文件的项目树。"""
    (root / "scripts").mkdir(parents=True)
    (root / "scripts" / "run.py").write_text('"""跑批。"""\n', encoding="utf-8")

    (root / "envs" / "mineru" / "conda-meta").mkdir(parents=True)
    (root / "envs" / "mineru" / "conda-meta" / "hist").write_text("x\n", encoding="utf-8")

    vendor = root / "vendor" / "upstream"
    vendor.mkdir(parents=True)
    (vendor / "LICENSE").write_text("MIT\n", encoding="utf-8")
    (vendor / "pyproject.toml").write_text("", encoding="utf-8")
    (vendor / "big.py").write_text("", encoding="utf-8")

    (root / "output").mkdir()
    (root / "output" / "r.csv").write_text("a,b\n", encoding="utf-8")

    link = root / "link"
    try:
        link.symlink_to(root / "scripts")
    except OSError:
        pass

    (root / "README.md").write_text("# X\n", encoding="utf-8")
    return root


def test_plan_skips_env_vendor_symlink_output(bp, tmp_path: Path):
    src = _fake_project(tmp_path / "proj")
    pl = bp.plan(src, tmp_path / "vault", "proj")
    trees = {pg["tree"] for pg in pl["pages"]}
    srcs = {Path(pg["src"]).name for pg in pl["pages"]}
    assert "scripts" in trees, "正常子目录必须建页"
    assert "run.py" in srcs, "正常脚本必须建页"
    assert not any(t.startswith("envs") for t in trees), "conda 环境不得建页"
    assert not any(t.startswith("vendor") for t in trees), "第三方仓库不得建页"
    assert not any(t.startswith("output") for t in trees), "数据产物目录不得建页"
    assert not any(t.startswith("link") for t in trees), "符号链接不得跟随"


def test_plan_notes_skipped_dirs_on_parent(bp, tmp_path: Path):
    """被跳过的目录须在父页登记(§3.2:仅在父页登记一句)。"""
    src = _fake_project(tmp_path / "proj2")
    pl = bp.plan(src, tmp_path / "vault", "proj2")
    noted = pl["skipped"].get("", [])
    assert "envs/" in noted
    assert "vendor/" in noted


# ------------------------------------------------------------ find_stale(只读报告)

def test_find_stale_reports_extra_pages(bp, tmp_path: Path):
    tgt = tmp_path / "vault"
    (tgt / "proj" / "sub").mkdir(parents=True)
    keep = tgt / "proj" / "a.md"
    extra = tgt / "proj" / "sub" / "old.md"
    keep.write_text("x", encoding="utf-8")
    extra.write_text("x", encoding="utf-8")
    (tgt / "proj.md").write_text("x", encoding="utf-8")
    stale = bp.find_stale(tgt, "proj", {str(keep), str(tgt / "proj.md")})
    assert stale == [str(extra)]


def test_find_stale_clean_when_all_planned(bp, tmp_path: Path):
    tgt = tmp_path / "vault"
    (tgt / "proj").mkdir(parents=True)
    a = tgt / "proj" / "a.md"
    a.write_text("x", encoding="utf-8")
    assert bp.find_stale(tgt, "proj", {str(a)}) == []


def test_find_stale_missing_tree_is_empty(bp, tmp_path: Path):
    assert bp.find_stale(tmp_path / "vault", "nope", set()) == []


def test_build_reports_stale_only_when_not_dry(bp, tmp_path: Path):
    """dry-run 不报 stale(不写盘不改动,派生的残留无意义)。"""
    src = _fake_project(tmp_path / "proj8")
    tgt = tmp_path / "vault"
    rep = bp.build(src, tgt, "proj8", dry_run=True)
    assert rep["stale"] == []


# ------------------------------------------------------------ ARCHITECTURE_AUDIT 前缀规则
# 用户 2026-09-18:「ARCHITECTURE_AUDIT.md 为审计产物,不进入档案。**任何** ARCHITECTURE_AUDIT.md 都不进」

def test_is_skip_name_exact_and_prefix(bp):
    assert bp.is_skip_name("ARCHITECTURE_AUDIT.md") is True
    assert bp.is_skip_name("ARCHITECTURE_AUDIT_v2.md") is True
    assert bp.is_skip_name("ARCHITECTURE_AUDIT_20260901.md") is True
    assert bp.is_skip_name("architecture_audit.md") is True          # 大小写不敏感
    assert bp.is_skip_name("README.md") is False
    assert bp.is_skip_name("my_ARCHITECTURE_AUDIT.md") is False       # 前缀须在开头


def test_arch_audit_variant_never_paged(bp, tmp_path: Path):
    for n in ["ARCHITECTURE_AUDIT.md", "ARCHITECTURE_AUDIT_v2.md"]:
        f = tmp_path / n
        f.write_text("x", encoding="utf-8")
        assert bp.is_pageable(f) is False, f"{n} 不得建页"
        assert bp.is_pageable(f, only_md=True) is False, f"{n} 记录型也不得建页"


# ------------------------------------------------------------ stale 不误报 --exclude 的子项目
# 回归:父树 `--exclude` 16 个子项目时,子项目自己的页不得被报成残留

def test_find_stale_excludes_subproject_pages(bp, tmp_path: Path):
    tgt = tmp_path / "vault"
    (tgt / "parent" / "subA").mkdir(parents=True)
    (tgt / "parent" / "subB").mkdir(parents=True)
    own = tgt / "parent" / "own.md"
    own.write_text("x", encoding="utf-8")
    # subA 有自己的档案位(被 --exclude),其页不算父树的残留
    (tgt / "parent" / "subA" / "a.md").write_text("x", encoding="utf-8")
    # subB 未被排除且不在计划内 ⇒ 真残留
    (tgt / "parent" / "subB" / "b.md").write_text("x", encoding="utf-8")

    stale = bp.find_stale(tgt, "parent", {str(own)}, exclude={"subA"})
    assert stale == [str(tgt / "parent" / "subB" / "b.md")]


def test_find_stale_excludes_subproject_folder_note(bp, tmp_path: Path):
    """被排除子项目的 folder-note 同级页(`<sub>.md`)也不得报残留。"""
    tgt = tmp_path / "vault"
    (tgt / "parent" / "subA").mkdir(parents=True)
    (tgt / "parent" / "subA" / "a.md").write_text("x", encoding="utf-8")
    (tgt / "parent" / "subA.md").write_text("x", encoding="utf-8")     # 同级 folder-note
    (tgt / "parent" / "own.md").write_text("x", encoding="utf-8")
    stale = bp.find_stale(tgt, "parent", {str(tgt / "parent" / "own.md")}, exclude={"subA"})
    assert stale == []


# ------------------------------------------------------------ §2.4.2 打开链接唯一实现
# 2026-09-18 加固:两个生成器曾各写各的 open_uri(半/全编码不同)⇒ 抽公共模块

def test_open_uri_is_fully_encoded(bp):
    """/ 必须编码为 %2F(§2.4.2 唯一口径)。"""
    u = bp._ou.open_uri("/Users/x/中邮/a.py")
    assert "%2F" in u and "%E4%B8%AD%E9%82%AE" in u
    assert "a.py" in u.replace("a.py", "a.py")   # 文件名可读部分不校验


def test_open_uri_cmd_ids(bp):
    o = bp._ou
    assert o.cmd_for("a.py") == "z6gt9ppm3p"
    assert o.cmd_for("a.sh") == "z6gt9ppm3p"
    assert o.cmd_for("r.html") == "q429vj69iu"
    assert o.cmd_for("m.md") == "wyoeow48fx"
    assert o.cmd_for("c.json") == "wyoeow48fx"


def test_build_pages_delegates_to_shared_module(bp):
    """工程型生成器必须走公共实现,不得自带编码逻辑。"""
    u1 = bp.open_uri(Path("/Users/x/中邮/a.py"))
    u2 = bp._ou.open_uri("/Users/x/中邮/a.py")
    assert u1 == u2
    assert "%2F" in u1, "工程型页也须全编码(此前为半编码,是混排根因)"


# ------------------------------------------------------------ §3.3② 功能句禁编造
# 2026-09-18:全库 237 页曾被渲染成 `> **功能**:{`(JSON 首行被当功能描述)

def test_json_never_yields_brace_as_function(bp, tmp_path: Path):
    f = tmp_path / "c.json"
    f.write_text('{\n  "a": 1\n}\n', encoding="utf-8")
    assert bp.extract_function_line(f) == ""


def test_yaml_toml_also_blank(bp, tmp_path: Path):
    for name, body in [("a.yaml", "key: value\n"), ("b.toml", "[section]\nx = 1\n")]:
        f = tmp_path / name
        f.write_text(body, encoding="utf-8")
        assert bp.extract_function_line(f) == "", f"{name} 不应取到功能句"


def test_py_docstring_still_extracted(bp, tmp_path: Path):
    f = tmp_path / "m.py"
    f.write_text('"""跑批工具。"""\nprint(1)\n', encoding="utf-8")
    assert "跑批工具" in bp.extract_function_line(f)


def test_py_raw_docstring_extracted(bp, tmp_path: Path):
    """2026-10-20: raw 字符串 docstring(`r\"\"\"`)此前未被识别,整页功能句变成 import。"""
    f = tmp_path / "m.py"
    f.write_text('r"""原始字符串文档。"""\nimport os\n', encoding="utf-8")
    assert "原始字符串文档" in bp.extract_function_line(f)


def test_py_without_docstring_imports_yield_blank(bp, tmp_path: Path):
    """无 docstring 的 .py 不得把 import/def 当功能句(规格 §3.3② 取不到就留空)。"""
    f = tmp_path / "m.py"
    f.write_text("import hashlib\nimport json\n\ndef main():\n    pass\n", encoding="utf-8")
    assert bp.extract_function_line(f) == ""


# ------------------------------------------------------------ 2026-10-20 凭据 / 审计范围
# 事故背景: insight-mcp/token.txt、paperlib/api_key.txt 会被 1:1 映射进 vault;
# Audit Concentration 的「含5把Key」文档可能随父项目重建被镜像。

def test_secret_files_are_not_pageable(bp):
    for name in ["token.txt", "api_key.txt", "api_keys.json", "credentials.json",
                 ".env", ".env.local", "server.key", "cert.pem", "id_rsa",
                 "some_secret_notes.md", "navshare 明细级使用说明(含5把Key).md"]:
        assert bp.is_skip_name(name), f"{name} 应跳过"


def test_normal_files_still_pageable(bp):
    for name in ["server.py", "README.md", "config.json", "requirements.txt",
                 ".env.example"]:
        assert not bp.is_skip_name(name), f"{name} 不应跳过"


def test_audit_report_files_are_not_pageable(bp):
    for name in ["审计报告_navshare_20261014.md", "审计文档_navshare_20261014.md"]:
        assert bp.is_skip_name(name), f"{name} 应跳过"


def test_secret_and_audit_dirs_in_skip_dirs(bp):
    assert "secrets" in bp.SKIP_DIRS
    assert "Audit Concentration" in bp.SKIP_DIRS


def test_codex_files_and_dirs_skipped(bp):
    """2026-10-20: Codex/其他智能体所需文件不纳入维护范围。"""
    assert bp.is_skip_name("AGENTS.md")
    assert ".codex" in bp.SKIP_DIRS


def test_sh_head_comment_still_extracted(bp, tmp_path: Path):
    f = tmp_path / "m.sh"
    f.write_text("#!/bin/bash\n# 启动脚本\nset -e\n", encoding="utf-8")
    assert "启动脚本" in bp.extract_function_line(f)
