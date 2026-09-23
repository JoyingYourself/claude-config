# 权威文档索引(外部依赖)

本 skill **不复制**任何规格 —— 规格的**唯一事实源**是下列外部文档。
本文件只回答三件事:**在哪 / 读什么 / 缺失怎么办**。

> ⚠️ 路径一律用 `~/` 形式,避免硬编码用户名。

---

## 一、必读(每次激活都读)

| # | 文档 | 读什么 | 角色 |
|:--:|---|---|---|
| 1 | `~/AccumulatingWisdom/vault_JoyingYourself/01-工程维护/00-项目判定总表.md` | 全表(或用 `scripts/read_table.py` 解析) | ★ **SSOT** —— 决定"建哪些、按哪型、落哪" |
| 2 | `~/AccumulatingWisdom/JoyingConsole/v1.0.0架构设计/EngineeringVault/工程维护-笔记特征规格.md` | 全文 | ★ **建档唯一规格依据** —— 各型要建哪些页 |

---

## 二、按需读(触发时才读)

| # | 文档 | 何时读 | 读什么 |
|:--:|---|---|---|
| 3 | `~/AccumulatingWisdom/JoyingConsole/v1.0.0架构设计/EngineeringVault/工程维护-操作要点.md` | 执行建档 / 维修前 | Ⅱ.4 建档流水线实操 · Ⅱ.5 易错点总清单 · Ⅱ.5b Claude-config 核查 |
| 4 | `~/AccumulatingWisdom/JoyingConsole/v1.0.0架构设计/EngineeringVault/工程维护-资产打开-ShellCommands手册.md` | 要写资产卡(打开链接)时 | 命令 id / URI 格式 / 字段 schema |
| 5 | `~/AccumulatingWisdom/JoyingConsole/v1.0.0架构设计/EngineeringVault/HANDOFF.md` | 涉及红线区 / 历史决策时 | 「🚫 交接红线」段 + 各轮决策记录 |
| 6 | `~/AccumulatingWisdom/JoyingConsole/v1.0.0架构设计/EngineeringVault/ATTENTION.md` | 动手改任何东西前 | 踩坑台账(只增不删) |

---

## 三、红线区(读到路径命中即停手)

| 路径 | 约束 |
|---|---|
| `~/AccumulatingWisdom/PaperDigest/`(**物理侧**) | **不修改 / 不重命名 / 不删除 / 不代跑其工作流** |
| ↳ 同上,vault 侧(`01-工程维护/AccumulatingWisdom/PaperDigest*`) | ✅ **建档已放行**(2026-09-18 用户:「建档,不改内容就没关系」)—— **只读镜像**,物理侧红线不变 |
| `vault_JoyingYourself/05-前沿学术/` | **内容不可动**(属 PaperDigest 管线) |
| `vault_JoyingYourself/Templates/05-论文精读模板.md` <br> `vault_JoyingYourself/Templates/05-深入分析笔记模板.md` | **不可动**(PaperDigest M4 将升级) |

---

## 四、缺失 / 漂移处理

| 情况 | 动作 |
|---|---|
| 文档 1(判定表)**不存在** | **停止**,报用户 —— 没有 SSOT 无法工作 |
| 文档 2(规格)**不存在** | **停止**,报用户 —— 没有规格不得建档(禁"凭印象建") |
| 文档 3-6 不存在 | **降级继续**,但**必须在报告里记一条**:`⚠️ <文档> 缺失,本次未按该文档执行` |
| 文档存在但内容与本文档描述**不符**(如章节名变了) | **以外部文档为准**;把偏差记入报告,报用户 |

> **原则**:外部文档是权威,**本 skill 的文件不是**。若两者冲突 → 信外部文档 + 报用户。

---

## 五、本 skill 自有文件(与上表无关)

| 文件 | 内容 |
|---|---|
| `references/table-schema.md` | 判定总表的**读取契约**(列语义 / 档案位格式 / 编号约定 / 子项判定) |
| `references/escalation.md` | **客观选项制**规则 + 各场景选项模板库 |
| `scripts/read_table.py` | 只读解析判定表 → JSON / 摘要 |
| `scripts/check_drift.py` | 表 ↔ 笔记 ↔ 物理 **三方漂移检测** |
| `scripts/build_pages.py` | **工程型建档生成器** —— 物理树 → vault 页(§3.1 全文件 1:1 映射 + §3.2/§3.2b 排除 + 树位护栏 + `stale` 残留报告) |
| `scripts/tests/` | 上述三脚本的单元测试(**97 用例**,2026-09-23 实测;`python3 -m pytest scripts/tests -q`) |
| `reports/` | 脚本输出目录(**不是**源码目录,勿把产物写进 `scripts/`) |
