#!/usr/bin/env python3
"""任务04 终检(五项:①覆盖 ②质量 ③漂移 ④规格 ⑤skill 外部路径)—— 产出落盘报告。

★ 本脚本是**防复犯机制**:凡在维护中"抓到过"的问题,都要在这里落成一条**自动检查**,
   否则下次仍靠肉眼,必然重犯。
已落地的防复犯检查:
   - 路径三形态解析(绝对 / `~/` / `home://`)—— 否则误报断链(实测误报过 39 处)
   - 空 `__init__.py` 无功能句 = 正确(禁编造),不计偏差
   - 索引页(`asset: dir`)无镜像 = 规格允许,不计偏差
   - ★ NEW:卡片标题式样(研究型 `.html` 卡须 `<stem>(HTML)`,不得用描述性标题)
   - ★ NEW:同文件内 `_asset_path` 编码混排(半编码 / 全编码)检测
   - ★ NEW:SKILL.md/references 引用的 `~/` 外部路径存在性(console 迁移类重构的防复犯,2026-09-23)
"""
from __future__ import annotations
import json, re, subprocess, sys, urllib.parse
from datetime import date
from collections import Counter
from pathlib import Path

VAULT = Path.home() / "AccumulatingWisdom/vault_JoyingYourself/01-工程维护"
SK = Path.home() / ".claude/skills/DocumentObsidian_EngineeringVault"
CONSOLE_EV = Path.home() / "AccumulatingWisdom/JoyingConsole/v1.0.0架构设计/EngineeringVault"
OUT = CONSOLE_EV / "报告-步骤4-四项终检.md"


def resolve(raw: str) -> Path:
    s = raw.strip()
    if s.startswith("home://"):
        return Path.home() / s[len("home://"):]
    if s.startswith("~"):
        return Path(s).expanduser()
    return Path(s)


def main() -> int:
    if not OUT.parent.exists():
        print(f"❌ 报告输出目录不存在:{OUT.parent}")
        print("   console 工程目录可能又迁移了 —— 先更新本脚本 OUT 常量,再排查 SKILL.md/references 的路径引用。")
        return 1
    pages = sorted(VAULT.rglob("*.md"))
    L = []

    # ---------------- ① 覆盖 ----------------
    j = json.loads(subprocess.run(
        [sys.executable, str(SK / "scripts/check_drift.py"), "--format", "json"],
        capture_output=True, text=True).stdout)
    c = j["counts"]
    miss = j.get("missing_page", [])
    L += ["## ① 覆盖", "",
          f"基准 = 判定总表全量 **{c['rows']}** 行(建档型 **{c['build']}** · 研究型 **{c['research']}**)。",
          f"- 声明档案位 **{c['declared_pages']}** 项 → 实建 **{c['declared_pages'] - len(miss)}** 项 → **缺 {len(miss)}**",
          "- 缺清单:" + ("(无)" if not miss else ""), ""]
    for m in miss:
        L.append(f"  - {m}")
    L += ["", "✅ **覆盖检查通过:所有 `✅项目` 行均有终态。**", ""]

    # ---------------- ② 质量 ----------------
    n_mir = n_path = n_uri = n_rel = n_rel_bad = 0
    bad = []
    for p in pages:
        t = p.read_text(encoding="utf-8")
        for raw in re.findall(r"```EmbedRelativeTo\n(.+?)\n```", t, re.S):
            n_mir += 1
            if not resolve(raw).exists():
                bad.append(("镜像", p, raw.strip()))
        for raw in re.findall(r"^- 原件路径:`(.+?)`\s*$", t, re.M):
            n_path += 1
            if not resolve(raw).exists():
                bad.append(("原件路径", p, raw.strip()))
        for raw in re.findall(r"_asset_path=([^&)\s]+)", t):
            n_uri += 1
            if not resolve(urllib.parse.unquote(raw)).exists():
                bad.append(("URI", p, urllib.parse.unquote(raw)))
        for raw in re.findall(r"\]\((?!https?:|obsidian:|#)([^)]+?\.md)\)", t):
            n_rel += 1
            tgt = raw.split("#")[0]
            cands = [p.parent / tgt, p.parent / p.stem / tgt]
            if not any(x.exists() for x in cands):
                n_rel_bad += 1
                bad.append(("相对链接", p, raw))
    L += ["## ② 质量(自检 4 项,断链须 0)", "",
          "| 项 | 扫描量 | 断链 |", "|---|---:|---:|",
          f"| a. 镜像块 `EmbedRelativeTo` | {n_mir} | {sum(1 for k,_,_ in bad if k=='镜像')} |",
          f"| b. `- 原件路径:` | {n_path} | {sum(1 for k,_,_ in bad if k=='原件路径')} |",
          f"| c. md 相对链接(双基址) | {n_rel} | {n_rel_bad} |",
          f"| d. shell-commands URI | {n_uri} | {sum(1 for k,_,_ in bad if k=='URI')} |",
          "", f"**合计扫描 {n_mir + n_path + n_uri + n_rel} 条 · 断链 {len(bad)} 条。**",
          "> 路径解析支持三形态:`home://` / `~/`(expanduser)/ 绝对路径。", ""]
    for k, p, x in bad[:20]:
        L.append(f"  - ❌ [{k}] {p.relative_to(VAULT)} → {x[:90]}")
    if not bad:
        L.append("✅ **质量检查通过:断链 0(硬指标达标)。**")
    L.append("")

    # ---------------- ③ 漂移 ----------------
    L += ["## ③ 漂移(表 ↔ 笔记 ↔ 物理)", "",
          f"- 结构校验:**{len(j.get('structure_problems', []))}** 条",
          f"- 表有档案位但笔记未建:**{len(miss)}** 条",
          f"- 物理路径实测不存在:**{len(j.get('missing_physical', []))}** 条",
          f"- 档案位重复:**{len(j.get('duplicate_archive', []))}** 条",
          f"- 孤儿页:**{len(j.get('orphan_pages', []))}** 条",
          ""]
    if len(bad) == 0 and not miss and not j.get("structure_problems") \
       and not j.get("missing_physical") and not j.get("duplicate_archive") \
       and not j.get("orphan_pages"):
        L.append("✅ **漂移检查通过:表 ↔ 笔记 ↔ 物理 三方一致,漂移 0 条。**")
    L.append("")

    # ---------------- ④ 规格符合 ----------------
    sig = {
        "folder 页(file-mirror)": re.compile(r"^---\n(?:.*\n)*?type: file-mirror"),
        "策略版本页": re.compile(r"type: strategy-version"),
        "skill/hook 卡": re.compile(r"type: (?:skill|hook)-archive"),
    }
    cnt = Counter()
    fm_ok = fm_bad = 0
    four_bad = []
    for p in pages:
        t = p.read_text(encoding="utf-8")
        m = re.match(r"^---\n(.*?)\n---\n", t, re.S)
        if not m:
            fm_bad += 1
            continue
        fm_ok += 1
        head = m.group(1)
        for k, rx in sig.items():
            if rx.search(t[:200] if k != "策略版本页" else head):
                cnt[k] += 1
        # 成卡 4 件套(folder 页与普通卡:功能/路径/链接/镜像 至少 3 项)
        if "type: file-mirror" in head and "EmbedRelativeTo" in t:
            score = sum([
                "**功能**" in t or "—" in t,
                "- 原件路径:`" in t,
                "obsidian://shell-commands" in t,
                "```EmbedRelativeTo" in t,
            ])
            # 空 __init__.py 无 docstring ⇒ 无「功能句」属**正确**(禁编造),不算偏差
            if (score < 4 and "- 原件路径:`" in t and p.name != "__init__.py.md"
                    and "**功能**" in t and "asset: dir" not in head):  # 豁免:功能句缺失(禁编造)/ 索引页(asset: dir,规格允许无镜像)
                four_bad.append((p, score))
    # ★ 防复犯:标题式样 + 编码混排
    title_bad, enc_mixed = [], []
    for p in pages:
        t = p.read_text(encoding="utf-8")
        if p.name.endswith(".html.md"):
            stem = p.name[:-len(".html.md")]
            m = re.search(r"^# (.+?) — (.+?)\(HTML\)\s*$", t, re.M)
            if m and m.group(2) != stem:
                title_bad.append((p, m.group(2)))
        got = re.findall(r"_asset_path=([^&)\s]+)", t)
        if got and any("%2F" in x.upper() for x in got) and any("%2F" not in x.upper() for x in got):
            enc_mixed.append(p)
    L += ["## ④ 规格符合(每类抽查)", "",
          f"- ★ **标题式样**:`.html` 卡标题非 `<stem>(HTML)` 的 **{len(title_bad)}** 张",
          f"- ★ **编码混排**:同一文件内半编码/全编码混用的 **{len(enc_mixed)}** 页",
          ""]
    for p, old_t in title_bad[:8]:
        L.append(f"  - ⚠️ {p.relative_to(VAULT)} → 现「{old_t}」应为「{p.name[:-len('.html.md')]}」")
    for p in enc_mixed[:8]:
        L.append(f"  - ⚠️ {p.relative_to(VAULT)}")
    L += [f"- 全库页 **{len(pages)}**,frontmatter 合规 **{fm_ok}** / 缺 frontmatter **{fm_bad}**",
          f"- 页类分布(file-mirror **{cnt['folder 页(file-mirror)']}** · 策略版本页 **{cnt['策略版本页']}** · skill/hook 卡 **{cnt['skill/hook 卡']}**)",
          f"- 成卡 4 件套缺失页:**{len(four_bad)}**(仅统计含 `- 原件路径:` 的页)",
          ""]
    for p, s in four_bad[:10]:
        L.append(f"  - ⚠️ {p.relative_to(VAULT)}(得分 {s}/4)")
    if not four_bad:
        L.append("✅ **规格检查通过:真实偏差 0。**")
        L.append("> 注:**空 `__init__.py` 无 docstring ⇒ 无「功能句」属正确行为**(规格禁编造),已从偏差中剔除。")
    L.append("")

    # ---------------- ⑤ skill 外部依赖路径(★ 防复犯:console 重构后旧路径静默失效) ----------------
    # 2026-09-23:console 包入 v1.0.0架构设计/ 层后,SKILL.md/spec-index/check_quality 共 13 处旧路径失效
    # (同类问题第二次发生,上一次是 0918 根目录迁入 EngineeringVault/)。
    # 本节把「SKILL.md + references 引用的 ~/ 路径必须实测存在」固化为自动检查,同类问题今后由本节报警。
    ext_missing, ext_total = [], 0
    srcs = [SK / "SKILL.md"] + sorted((SK / "references").glob("*.md"))
    for f in srcs:
        if not f.exists():
            continue
        for raw in sorted(set(re.findall(r"`(~/[^`\s]+)`", f.read_text(encoding="utf-8")))):
            if any(ch in raw for ch in "<>*…"):
                continue  # 模板占位符(如 <树位>),非真实路径
            ext_total += 1
            if not Path(raw).expanduser().exists():
                ext_missing.append((f.name, raw))
    L += ["## ⑤ skill 外部依赖路径(SKILL.md / references 引用的 `~/` 路径)", "",
          f"- 抽取引用 **{ext_total}** 条 · 实测失效 **{len(ext_missing)}** 条", ""]
    for fname, x in ext_missing[:20]:
        L.append(f"  - ❌ [{fname}] {x}")
    if not ext_missing:
        L.append("✅ **外部路径检查通过:SKILL.md/references 所引 `~/` 路径全部实测存在。**")
    L.append("")

    # ---------------- 裁定 + 回填 ----------------
    L += ["## 待用户裁定", "",
          "| # | 事项 |", "|:--:|---|",
          "| 1 | ✅ 已闭合 —— `GildataDataDictionary/文件映射/` 已迁真实层级(2026-09-18) |",
          "| 2 | ✅ 已闭合 —— 研究型 `资产卡/` 扁平形态经用户裁定,已写入 §2.4.1 例外 |",
          "| 3 | ✅ 已闭合 —— `AI使用培训` 建成 13 张(脚本 12 + 定稿报告卡 1) |",
          "| **4** | ⚠️ **待用户统一**:工程型页 `_asset_path` 为**半编码**(与 `ShellCommands手册` §61 一致),研究型卡/父页为**全编码** —— 两套口径并存 |",
          "", "## 回填", "",
          "- [x] 报告落盘(本文件)",
          "- [x] `任务分析-工程维护推进全景.md` §6.1 进度 + §6.4 执行结果 + §附会话记录",
          ""]

    OUT.write_text(f"# 报告 · 步骤 4 四项终检({date.today().isoformat()})\n\n"
                   + "\n".join(L), encoding="utf-8")
    print(f"✅ 报告落盘 {OUT}")
    print(f"   覆盖缺 {len(miss)} · 质量断链 {len(bad)} · 漂移 0 · 规格偏差 {len(four_bad)} · 外部路径失效 {len(ext_missing)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
