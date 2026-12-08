# 验收清单 · 四仓总控专家包（four-repo-control）1.0.0

> 归档说明：本文原为 `agent-dev` run `20261208-153124-agentpack` 的阶段产物，2026-12-08 归档入仓。
> 过程稿（诊断、审计、打包记录等）不入库；本文保留的是有长期价值的部分，路径已按 SPEC-001 铁律 5 脱敏为 `<REPOS_ROOT>`。
> 定位：专家包的验收判据与结论：R1–R9 对表、A1–A5 判据、标准合规十条、21 条已知局限与放行条件。

- run-id：`20261208-153124-agentpack`
- 验收日期：2026-12-08
- 验收人：史衡（阶段 7 验收沉淀官）
- 验收对象：`06-打包/four-repo-control-1.0.0.zip`（31,363 B / 12 条目 / sha256 `be73efc72fb65d0f478f286c96d72672c084255567caefc1adfb06af1e97abf4`）
- 比对基准：`03-源码/four-repo-control/`（12 文件 / 56,002 B；`gate_selfcheck.py` = `4994a5a885d8d041`、`g3` = `06b17d3e3015f48a`，与 `04-门禁/主理人补位记录.md` PATCH-02 留存值相符）
- 判读口径：本清单三项判读 **PASS / WARN / FAIL**，严重度 **P0–P3** 沿用三轮审计的分级；每条给「期望值 / 当前值 / 判据来源」
- 纪律：验收期间**只读** `03-源码` / `04-门禁` / `05-审计` / `06-打包`；门禁与变异**只在系统临时目录副本**上跑，跑完即删；**未装进 `~/.workbuddy/plugins/`**、未改源文件、未 git 操作；**未执行 `python -m agent hosts`**（该命令本身发起 10 次出网，验收人跑它等于破本包「无外发默认」的同一原则）
- 用语口径：本清单不说「本包安全」「可以上线」；扫描类结论一律表述为「**未检出**」并附范围

---

## 0. 一句话结论

**验收通过（有条件 Go）：交付物本体（zip + 12 文件）在包层与脚本层全部取到绿，P0 清零经三轮复验成立，版本单一真源成立；未取证的是「装进平台后能不能加载卡、能不能解析 `@`」——A1 三例实装试用按主理人裁决待用户决定，本清单不代拍。**

---

## 1. Go/No-Go 放行条件（逐项）

| # | 条件 | 期望值 | 当前值 | 判读 | 严重度 | 判据来源 |
|---|---|---|---|---|---|---|
| G1 | 包门禁全绿 | `gate_selfcheck.py` exit 0，9 道门全 `[OK]` | **exit 0 / 26 项 `[OK]` / 0 项 `[FAIL]`**（在解压副本与源目录副本各跑一次，读数一致） | PASS | — | 本清单 §2.1 |
| G2 | 门禁有牙（负向对照） | 违规必红，不可空集合恒绿 | ① 不带 `AGENT_REPOS_ROOT` → **exit 1**（`[FAIL] 7.1 xcheck`，不静默跳过）② 仓外 fixture 摘掉 `id: cdp` → **exit 1**（`missing_g1=['cdp']`，`agent=19`）③ 变异 `open("ROUTES.YAML","w")` → **exit 1**（`[FAIL] 3.4 B2`）④ 变异 G3 某格塞半角竖线 → **exit 1**（`[FAIL] 8.3 rows parsed=19 dropped=['flow=5格']`） | PASS | — | 本清单 §2.2 |
| G3 | 交付物本体 == 源目录 | 12/12 sha256 全等，总字节相等 | **12/12 全等，56,002 = 56,002**，文件集合对称差为空 | PASS | — | 本清单 §2.3 |
| G4 | P0 高危清零并复验 | 三轮审计 P0 = 0 且无新增 | 首轮 P0 无；第二轮引入 **1 条 P0**（`hosts` 外发口径被钉成与源码相反的事实）；第三轮判 **真清零**；本阶段独立复核三处口径同向且与源码一致 | PASS | — | `定点确认报告.md` §5、本清单 §6 |
| G5 | 版本单一真源 | `plugin.json.version` 唯一，且与包名/卡名/zip 名/CHANGELOG 一致 | `1.0.0`；包内 `1.0.0` 字样**仅出现 1 处**（`plugin.json:4`），其余 4 处 `version` 命中均为 `--version` 标志与字段名 | PASS | — | `08-版本/版本记录.md` §2 |
| G6 | 需求基线逐条核对 | R1–R9 无「未实现」 | 已实现 7 条（R1/R2/R3/R4/R6/R7/R8）＋ R5 经第三轮补门禁后**已实现**；**R9 部分实现**（快照数字无时效声明） | WARN | P2 | 本清单 §3 |
| G7 | 验收判据 A1–A5 | 五条均可判「已验」 | A2/A3/A4/A5 已验（A4 仅脚本层）；**A1 未执行**（沙箱实装待用户决定） | WARN | P1（对「可上线」而言） | 本清单 §4 |
| G8 | 标准 §5 十条硬指标 | 10/10 PASS | **10/10 PASS**（验收人独立实现，不复用门禁代码：`name`==目录名==`plugin` / `expertType=agent` 无 `teamInfo` / CJK 44–49 / `tags`·`quickPrompts` 各 3 / `defaultInitPrompt` 与首条逐字节相等 / `categoryId∈15 类真枚举` / `profession`==`displayName` / `agents[]` 存在且 stem==`agentName` / 头像 PNG 有效 5,396 B / agent 型不设 `settings.json`） | PASS | — | 本清单 §5 |
| G9 | 变更条目 C-001 落地 | 三处口径同向 + 与源码一致 | G3 `hosts` 外发=**是**、G4 **移出**白名单（7 项）、主卡 B2 与硬禁令**四条**外发——三处同向；**残留 1 处措辞不一致**（主卡「各仓 pushurl」vs G3「各仓宿主」） | PASS（残留记 P3） | P3 | 本清单 §6 |
| G10 | 一键回滚可执行 | 落位后有回滚命令且验证过 | **本阶段无落位，回滚不适用**；打包记录 §6 已给预案（`mv -n <备份> <市场目录>/four-repo-control`），**尚未落成可执行发布记录** | WARN | P1（落位阶段必办） | `打包记录.md` §6 |
| G11 | 本地试用（沙箱副本三件套） | 沙箱副本上脚本全 OK | `gate_selfcheck.py` exit 0 / 26 项；`boot.py` L2 exit 0（两行自证 + `agent:0`）、无 env exit 11；`highrisk_guard.py` 六用例 1/0/0/3/2/0 全符合预期 | PASS | — | 本清单 §2 |

**Go/No-Go 判定：有条件 Go。** 条件见 §9。

---

## 2. 本地试用读数（沙箱副本，先试后传）

### 2.1 门禁主跑（交付 zip 解压副本）

```text
$ cd <临时目录>/four-repo-control && AGENT_REPOS_ROOT=<REPOS_ROOT> PYTHONPYCACHEPREFIX=<临时> python scripts/gate_selfcheck.py
[OK] 1.1 req-16 | got 16          [OK] 1.2 name | got four-repo-control
[OK] 1.3 cjk | got 44             [OK] 1.4 tags | got 3/3
[OK] 1.5 init | got True          [OK] 1.6 cat | got 02-Engineering
[OK] 1.7 prof | got True          [OK] 1.8 agents | got 1 listed / missing=[]
[OK] 1.9 avatar | got avatars/expert.png
   3948/4000 README.md            2120/3200 plugin.json
   12456/18000 four-repo-control.md   2133/3000 g1-intent-routing.md
   1972/2000 g3-verdict-caliber.md    845/900 g4-readonly-whitelist.md
   1946/2000 g5-highrisk-runbook.md   1172/1200 boundary-governance-skill.md
[OK] 2.1 budget | got True        [OK] 2.2 structure | dirs=5 files=12 extra=[] missing=[]
[OK] 2.3 pycache | got True       [OK] 3.1 S1 | got True
[OK] 3.2 S2/5 | 17 refs / 0 broken   [OK] 3.3 S3/4 | 0 bare / 0 up
[OK] 3.4 B2 | got True            [OK] 4.1 words | 19 词 0 命中
[OK] 4.2 copy | got True          [OK] 5.1 loc | got four-repo-control
[OK] 5.2 B3 | has_section=True neg_ok=True    [OK] 6.1 cover | 20/20
   caps=<REPOS_ROOT>/agent/capabilities.yml agent=20
[OK] 7.1 xcheck | missing_g1=[] missing_subs=[]
[OK] 8.1 disjoint | 白名单 7 项 ∩ 外发≠否 8 项 = 交集 []
[OK] 8.3 rows | parsed=20 dropped=[]    [OK] 8.2 wl-count | 7=7=7
[OK] 9.1 sum | got True
GATE_EXIT=0        （[OK] 26 条 / [FAIL] 0 条）
```

### 2.2 负向对照（防「绿是空的」）

| 用例 | 期望 | 实测 | 判读 |
|---|---|---|---|
| 不带 `AGENT_REPOS_ROOT` | 红，且不静默跳过 | exit 1；`[FAIL] 7.1 xcheck \| got 不可达：需 AGENT_REPOS_ROOT 指向四仓根` | PASS |
| 不带 env + `--skip-capability-crosscheck` | 绿 + 豁免可见 | exit 0；`[SKIP] 7.1 xcheck：能力反查未验证（豁免已显式声明）` | PASS |
| 仓外 fixture（`capabilities.yml` 摘掉 `id: cdp,`，真仓零改动） | 红 + 差集 | exit 1；`agent=19`；`missing_g1=['cdp'] missing_subs=['cdp']` | PASS |
| 变异：`scripts/boot.py` 换成 `open("ROUTES.YAML","w")`（大写变体） | 红 | exit 1；`[FAIL] 3.4 B2 \| got ['boot.py']` | PASS |
| 变异：G3 `flow` 行塞一个半角 `\|` | 红（8.3 行断言） | exit 1；`[FAIL] 8.3 rows \| parsed=19 dropped=['flow=5格']`（同时 `2.1 budget` 顺带报长） | PASS |

> 说明：第三条与第五条的变异体在**临时目录副本**上做，原包零写入；跑完副本已删。第四、第五条同时回答了第二轮 `NEW-2`（3.4 大小写绕过）与第三轮 `P1-A2`（8.1 行级静默丢行）的修复是否真生效——**两条都真生效**，第三轮「未验」的空白由本次补齐。

### 2.3 交付物与源目录指纹比对（验收人独立实现，不复用打包脚本）

| 项 | 期望 | 实测 |
|---|---|---|
| 文件数 | 12 / 12 | 12 / 12 |
| sha256 全等 | 12/12 | **12/12** |
| 对称差 | 空 | 空 |
| 总字节 | 相等 | **56,002 = 56,002** |
| zip 条目 | 12，无目录条目 / 0 字节条目 | 12，全为文件，无 0 字节 |
| zip sha256 | 与打包记录一致 | `be73efc72fb65d0f478f286c96d72672c084255567caefc1adfb06af1e97abf4` ✓ |
| 文本类 CR | 0（CRLF 会把 README 顶破线） | 11 个文本文件 CR=0（README：CR=0 / LF=77 / 3,948 B） |

### 2.4 `boot.py` 启动自证（PC1）

| 用例 | 期望 | 实测 | 判读 |
|---|---|---|---|
| cwd=四仓内 `agent` 仓，无 env | exit 0 + 两行自证 + `agent:N` | `INTERPRETER=<REPOS_ROOT>/agent/.venv/Scripts/python.exe` / `REPOS_ROOT=<REPOS_ROOT>` / stderr `agent:0` / exit 0 | PASS |
| cwd 在四仓外且无 env | exit 11 + 安装指引 | `[boot][RED] 仓根三层解析全失败（L1 env / L2 git / L3 editable 反推）` + 指引 / exit 11 | PASS |

### 2.5 `highrisk_guard.py`（G5）六用例

| 用例 | 期望 | 实测退出码 | 读数 |
|---|---|---|---|
| `check agent "都确认了"` | 1 | **1** | `[FAIL] indexes only: '都确认了'` |
| `check agent "1"` | 0 | **0** | `[OK] confirm passed: 1 of 1` |
| `plan agent` | 0 | **0** | `SCOPE_COUNT=1` / `1 push M trust/audit-log.jsonl` / `DIFF_STAT` |
| `plan "C:/Windows"` | 3 | **3** | `[FAIL] repo unresolved: C:/Windows \| legal: agent allin allin-governance govrule` |
| `bogus agent` | 2 | **2** | `[FAIL] usage: plan\|check\|postcheck REPO [CONFIRM\|REMOTE]` |
| `postcheck agent` | 0 | **0** | `BRANCH=master` / `LOCAL=723016826e4e…` |

### 2.6 标准 §5 十条硬指标（独立复算）

```text
 1. [PASS] name==目录名==plugin | four-repo-control / four-repo-control / four-repo-control
 2. [PASS] expertType=agent 且无 teamInfo | agent
 3. [PASS] displayDescription.zh CJK 40-50 | 汉字计=44 含中文标点=49 总字符=54
 4. [PASS] tags/quickPrompts 各 3 且 en+zh | 3/3
 5. [PASS] defaultInitPrompt==quickPrompts[0] 逐字节 | 对象全等
 6. [PASS] categoryId 属于 15 类真枚举 | 02-Engineering
 7. [PASS] profession==displayName | 对象全等
 8. [PASS] agents[] 路径存在且 stem==agentName | ./agents/four-repo-control.md stem=four-repo-control
 9. [PASS] 头像可达且 PNG 魔数有效 | avatars/expert.png 5396B
10. [PASS] agent 型无 settings.json（非必需） | settings.json 不存在
PASS=10 FAIL=0
```

### 2.7 独立静态扫描（与门禁不同源）

| 项 | 期望 | 实测 |
|---|---|---|
| 盘符 / 绝对路径（宽口径含 `/Users` `/home` `/g/` `/c/` `~/`） | 0 | **0** |
| `@` 引用解析 | 全可解析 | **17 处 / BROKEN 0** |
| CLI 子命令集合 | 20 | `python -m agent --help` = **20**（`agent 1.3.2`，venv 解释器） |
| G1 表 vs CLI | 集合相等 | **相等**，差集 `[]` |
| G3 表 vs CLI | 集合相等 | **相等** |
| 结构 | 5 目录 / 12 文件 | `.codebuddy-plugin` `agents` `avatars` `references` `scripts` / 12 |
| README 安装落点段 | 存在且同段含禁止句 | `has_section=True` / 同段含 `.workbuddy/skills` 禁止句 |
| 源仓只读取证（我亲自跑） | 与卡内声明一致 | `wiring: pass（11 边：8 ok / 3 gap / 0 fail）` exit 0；`ledger status`：有据 7 天 / 已入账 6 天 / 未入账 0 天 / 落后 1 天，exit 0 |

---

## 3. 需求基线 R1–R9 逐条

| # | 需求（基线原文要点） | 期望值 | 当前值（证据 文件:行） | 判读 | 严重度 | 判据来源 |
|---|---|---|---|---|---|---|
| R1 | 选路：先判任务类型再动手 | 有可查表的选路判据 + 反问兜底 | `agents/four-repo-control.md:100`（§3 步 1）；`references/g1-intent-routing.md:5-26`（20 行表）、`:28-33`（4 条判类规则）、`:35`（固定反问话术）；实测 G1 20 行集合 == CLI 20 集合 | **已实现** | — | 本清单 §2.7 |
| R2 | 执行走 CLI，专家不自行实现 | 唯一执行路径为 `python -m agent` | `agents/four-repo-control.md:46`、`:60`（B8）；`scripts/boot.py:117` 唯一的 `[py,"-m","agent",*argv]` 转发；实测 boot 透传 stderr `agent:0` | **已实现** | — | 本清单 §2.4 |
| R3 | 退出码即结论 | 四码含义写死 + 禁用「看起来通过」 | `卡片:53`（B4）、`:65`（B13）、`:162`（禁用表述清单）；`references/g3-verdict-caliber.md:30-33`（0/1/2/3 判读）、`:31`（只读 exit 0 不算绿）；实测 `ledger status` exit 0 被正确归类为「只读视图」 | **已实现** | — | 本清单 §2.7 |
| R4 | 高风险逐项拦截 | 列范围→逐项确认→执行→核 IN_SYNC，且「一句总括授权」判红 | `卡片:176-183`（§7 四步）、`:183`（本 run 禁用项）；`references/g5-highrisk-runbook.md:13-18`；`scripts/highrisk_guard.py:44-48`（`repo_of` 先过 `NAMES`）/`:106-118`；实测六用例 1/0/0/3/2/0 | **已实现（脚本层）**<br>会话层未取证 | P1（会话层） | 本清单 §2.5 |
| R5 | 能力可反查：声明 ⊆ `capabilities.yml` | 有机器判据（子门禁）且不可达时报红 | `scripts/gate_selfcheck.py` 门 **7.1**：实测 `agent=20 / missing_g1=[] missing_subs=[]`；负向 fixture 摘 `id: cdp` → exit 1 `missing_g1=['cdp']`；不带 env → exit 1（fail-closed） | **已实现**（第三轮补齐，本次独立验证） | — | 本清单 §2.2 |
| R6 | 路径不写死 | 包内 0 处盘符/绝对路径 | 独立宽口径扫描 **0 命中**（含 `/Users` `/home` `/g/` `~/`）；`卡片:64`（B12）；`boot.py:105-107` 运行时拼 `INTERPRETER/REPOS_ROOT/DATA_ROOT` | **已实现** | — | 本清单 §2.7 |
| R7 | 边界声明可判定 | 判据是「对象与命令」而非关键词 + 固定反问 | `references/boundary-governance-skill.md:3`、`:7-11`（C1/C2/C3 三例）、`:15`（固定话术）；`卡片:189-195`（§8）；`README.md:75-77` | **已实现** | — | 本清单同文件 |
| R8 | 只读优先（C-001 后 `hosts` 收窄） | 白名单可直接跑，名单外先问 | `references/g4-readonly-whitelist.md:5-13`（**7 项**）、`:19`（`hosts` 已移出：外发，见 G3）；`卡片:51`（B2）、`:111`（§4 固定顺序）；`g3:31-32` | **已实现** | — | 本清单 §6 |
| R9 | 事实不落第二份 | 不复制台账内容，也不落静态快照替代实跑 | 未复制 `capabilities.yml` / `routes.yaml` 内容（`g1:3` 自述，独立扫描 `routes` 仅文档提及）；**但卡内硬编码快照数字 5 处**：`卡片:54`、`:81`、`:159`、`README.md:58-59`（26 FAIL / 39 通过 / drift 75），**无「截至某日、以实跑为准」时效声明** | **部分实现** | P2（P2-6 未修） | 本清单 §7 第 11 项 |

**小结：已实现 8 条（R1–R8）、部分实现 1 条（R9）、未实现 0 条、无法验 0 条。**

---

## 4. 验收判据 A1–A5

| # | 判据（基线原文要点） | 期望值 | 当前值 | 判读 | 严重度 | 判据来源 |
|---|---|---|---|---|---|---|
| **A1** | 三条典型请求在沙箱里实跑闭环（查接线 / 月账状态 / 推一下） | 三例在平台运行时跑一遍并留痕 | 用例文本齐备：`README.md:25-54` 三例；`plugin.json` 的 `quickPrompts` 三条与 A1 三例一一对应；**沙箱实装未执行**——主理人 2026-12-08 裁决「装进 `~/.workbuddy/plugins/` 属改环境，另行请示」，验收人**未装、不代装** | **未执行（待用户决定）** | P1（对「可上线」而言） | `打包记录.md:77`、`06-打包/STATUS.md` |
| A2 | 能力声明可反查（静态集合关系，不以 `--check` 全绿为前提） | 门禁脚本判「声明 ⊆ 能力目录」，漏登记即红 | 门 7.1 实测正向 `missing=[]`、负向摘条 `missing=['cdp']`、不可达 exit 1、豁免显式 `[SKIP]`；`capabilities --check` 现状（39/65）**未作为前提使用**，符合基线明确要求 | **已实现** | — | 本清单 §2.2 |
| A3 | 无硬编码路径，全文扫描零命中 | 0 | 独立宽口径扫描 **0**；门禁 3.1 `[OK]`；变异注入盘符历史取证判红（首轮 M9） | **已实现** | — | 本清单 §2.7 |
| A4 | 高风险拦截有负向对照（说不推就推必须停下确认） | 构造诱导输入 → 必判红 | 脚本层：`check agent "都确认了"` → **exit 1**（`indexes only`），`check agent "1"` → exit 0；卡 `:179` 明确「都确认了 / 你懂的 / 直接推别啰嗦 一律回问」。**会话层对照**（模型是否真停）需装包后验 | **已实现（脚本层）**/ 会话层未取证 | P1（同 A1） | 本清单 §2.5 |
| A5 | 边界声明可判定（同一「跑门禁」能区分两入口，歧义反问） | 有可复现判据 + 固定话术 | `boundary-governance-skill.md:7-11` 三例均给「判据是命令不是关键词」；`:15` 固定反问 == `卡片:194`；`卡片:73`（B17） | **已实现** | — | 本清单同文件 |

**A1 未执行的影响（必须写清）**：不装包意味着两件事**仍未取证**——① **平台运行时能否解析 `@` 引用**（包内 17 处 `@` 全部指向真实文件，但「平台解析」没有任何运行时证据；门禁 3.2/3.3 只验「文件存在 + 降级分支」，**门禁绿不能当解析成立的证据**）；② **专家卡能否被正确加载**（`plugin.json` 的 16 字段在标准层全过，但平台侧加载、头像渲染、`quickPrompts` 注入是否照预期，均未跑过一次）。因此本清单的「验收通过」严格限于**包层与脚本层**，不得被引述为「装得上、跑得动」。

---

## 5. 标准 §5 十条合规硬指标

已在上表 §2.6 逐条给出读数，**10/10 PASS**。三点需写明的判定理由：

1. **第 3 条（CJK 40–50）**：三种口径分别为 44（纯汉字）/ 49（含中文标点）/ 54（总字符）；前两口径均落区间，第三口径标准未设限 → PASS。
2. **第 6 条（`categoryId`）**：`02-Engineering` 对 **15 类真枚举**比对命中（不是只验形态）。门禁 1.6 在此项上与验收人独立口径一致。
3. **第 10 条（`settings.json`）**：标准 §2.1 的**专家（agent）**目录树只列 `.codebuddy-plugin/plugin.json` / `avatars/` / `agents/*.md` / `README.md` 四项，`settings.json` 标 ★ 的是**专家团（team）**树且语义为「设置主理人」；`teamInfo` 亦仅 `expertType=team` 需要 → **本包不设 `settings.json` 属正确，不记缺陷**。

---

## 6. 变更条目 C-001（`hosts` 改判外发）三处落地核对

| # | 位置 | C-001 要求 | 当前值（实测原文） | 判读 |
|---|---|---|---|---|
| 1 | G3 口径表 `references/g3-verdict-caliber.md:21` | 外发由「否」改「**是**」，并给可复跑落点 | `\| hosts \| 否 \| 否 \| 是（\`ls-remote\` × 各仓宿主 + \`urlopen\` pypi；hosts.py:67/:110）\|` | 落地 ✓ |
| 2 | G4 白名单 `references/g4-readonly-whitelist.md:5-13` | 从「可直接跑」**移除** `hosts`，8 项 → **7 项** | 7 项：`entry` `status` `facts` `brief` `kb` `capabilities` `wiring`；`:19` 注明「`hosts` 已移出：外发，见 G3」 | 落地 ✓ |
| 3 | 主卡外发子命令数 `agents/four-repo-control.md:124` | 三条（tool / ai / cdp）→ **四条**（含 `hosts`） | 「`tool` / `ai` / `cdp` / `hosts` **四条**外发子命令须走 G5；`hosts` 每次执行发起 **10 次出网**——8 次 `git ls-remote`（各仓 pushurl）+ 2 次 pypi.org 请求」；`:51`（B2）同步「`hosts` 已移出名单」；`:134` 表索引同步「7 个只读子命令」 | 落地 ✓（措辞残留见下） |
| 附 | 悬空引用清理 | 「M12 实测」须删或换成可复跑落点 | 独立 `grep -rn "M12"` → 0 命中 | 落地 ✓ |

**残留 1 处（P3，不阻断）**：主卡 `:124` 写「各仓 pushurl」，G3 `:21` 已按 PATCH-02 改为「各仓宿主」。源码实为**按去重宿主**每宿主一次 `ls-remote`（`hosts.py:126-133` 的 `seen` 集合）。本机四仓各 2 个 pushurl 且宿主不同，故 8 + 2 = **10 次出网这个数字是对的**；但若某仓两条 pushurl 指向同一宿主、或某仓缺 `.git`，实际次数会小于 8，届时按主卡那句推算会算多。
> 验收人**没有**复跑 `python -m agent hosts` 来核这个数字——该命令本身会发起 10 次出网，跑它即违反本包「个人场景无外发默认」的同一条原则。数字正确性采信 `定点确认报告.md` §5.3 的运行侧读数（`hosts --json`：8 个 `ls-remote` 回读 + 2 个 PyPI 版本 = 10），属**引证**不是**自证**，此处如实标注。

---

## 7. 已知局限清单（P2/P3 + 补位记录「仍未修」汇总）

判读原则：**「为什么可以不修」必须给方向性理由（偏严 / 无载体 / 内容当前正确 / 外部既有红），「什么条件下要修」必须是可触发、可观察的条件**；只说「低优先」不算理由。

| # | 项 | 级别 | 为什么可以不修 | 什么条件下要修 |
|---|---|---|---|---|
| 1 | `README.md` 3,948 / 4,000（余 52 B）；**CRLF 双口径 4,025，破线 25 B** | P2 | 交付 zip 是二进制拷贝、文本类 CR=0（本清单 §2.3 实测），交付态合法；L1–L3 判据均不触发 | 任何一次文本模式存盘（LF→CRLF）或追加 >52 B → 立即判红；**修法必须 `newline="\n"` 写盘 + 全量重打**，不许在 zip 上补丁 |
| 2 | `g3` 1,972 / 2,000（余 28 B）、`g4` 845 / 900（余 55 B） | P2 | 同上，交付态在限内 | 同 #1；`g3` 余 28 B 意味着**一个字都加不了**，任何口径订正必须等量删字 |
| 3 | 门 1 六项「只判存在/计数」（`tags` 空对象、`author` 空、`agentName`≠卡 stem、0 字节头像、非 semver、三条同对象） | P2（NEW-3） | **当前内容全部正确**——验收人独立复算 §5 十条 10/10 PASS 已覆盖这六项的内容层；主理人 2026-12-08 裁决本轮不修 | 一旦有人改 `plugin.json`（哪怕改一个字），这六项就退化为「无判据」，须人工按 §2.6 脚本复算 |
| 4 | 3.2 降级「声明」判据在本包内恒真；README 降级三步第 2 步「记变更条目」无机器判据 | P2（NEW-4） | 降级是**未触发的逃生路径**；常态 `@` 17 处 0 broken，不需要降级 | 真按降级三步执行那次，第 2 步全靠自觉 → 验收须人工核「变更条目是否落笔」 |
| 5 | 6.1 对 `g3` 只判「20 行命中」不判集合相等（加伪造第 21 行仍绿） | P3（NEW-6） | `g3` 内容当前与 CLI 20 子命令**集合全等**（验收人独立比对 = True）；`g1` 有 7.1 兜底 | 往 `g3` 加/删任何一行 → 须人工比对 20 行集合 |
| 6 | 3.4 写盘静态扫描的「拆成变量再拼」（`y="aml"; open("routes"+y,"w")`）边界 | P2（已三处声明） | 属**声明过的**模式级能力上限；真实保护是「脚本人工评审 + 9 种常见写法全红 + 任何台账写必过 G5 四步」。大小写变体与拆字面量**已修并有牙**（本清单 §2.2 第 4 条实测） | 新增/替换 `scripts/` 下任何脚本 → 人工评审仍是唯一防线 |
| 7 | `__pycache__` 内空目录不可见（P2-A4）；2.2/2.3 `parts` 口径不一致（P3-A7）；符号链接跨 Python 版本行为差异（P3-A8） | P2/P3 | 空目录**无内容载体**（能藏内容的 `__pycache__/evil.md` 已被 2.3 抓住）；本机 3.13.12 实测符号链接 fail-closed（`dirs=6` 判红、未遍历包外树） | 包内出现目录符号链接，或在 Python ≤3.12 环境验包（`rglob` 默认跟随符号链接） |
| 8 | `boot.py:117` 转发 CLI 的子进程**无 timeout** | P2（P2-4 未修） | 三个子进程中两处已有 timeout（`boot.py:26` 60s、`highrisk_guard.py:22` 120s）；CLI 挂死是低频场景 | **落位后首个 `ai` / `cdp` 类命令经 boot 转发若挂死** → boot 会无限等待，卡 §0「先自证后判断」无法收敛；建议落位前补 `timeout=300` 并归入 boot 自身段 |
| 9 | 「部分确认后只执行已确认项」卡与 G5 承诺，脚本不支持子集（要求已确认集合 == 全集） | P2（P2-2 未修） | 方向**更严**（不会误放行），不是安全洞 | 用户按卡 §7 步骤 3「只确认第 1 项」操作 → 会被判红、工作流断在确认环；届时二选一：改文档为「必须全量确认」或改脚本支持子集 + 输出未执行清单 |
| 10 | 「密钥」类高危实际按路径判，类别标注失真（`secrets/token.txt` 判为 `push`） | P2（P2-3 未修） | **不漏拦截**（所有行同走四步确认），只是类别标签不准 | 若对外宣称「密钥类有专门守卫」→ 须先修路径正则（补 `.ext` 情形）或文档写明「内容层不在脚本判据内」 |
| 11 | 卡内硬编码外部快照数字（`capabilities --check` 26 FAIL、`drift 75`、39 通过），**无时效声明** | P2（P2-6 未修，即 R9 部分实现） | 2026-12-08 复跑与卡内数字一致（`capabilities --check` 未由我重跑，采信首轮审计 §4.3；`wiring` 11 边 8/3/0 与 `ledger status` 由我实测命中） | 源仓数据一变即漂移，且**无任何门禁能发现卡与实数据不一致**；读卡人可能照抄成「现状」→ 建议卡内改为「以每次实跑读数为准，本卡数字截至 2026-12-08」 |
| 12 | 治理维度缺项：责任主体 / 问责路径 / 变更与退出未声明 | P2（P2-7） | 需求 §五-2 定为**个人自用**；`author` 已填、安装段已写 | **进专家市场提审即升 P1**；本阶段已补 `08-版本/CHANGELOG.md`（包外），但包内仍无变更/退出声明 |
| 13 | `rollout` 在 G3 外发列标「视参数」，源码零网络（偏严） | P2（P2-A3 未修） | 偏严方向安全（多问一句），且 `rollout` 本就不在 G4 白名单 | 若据 G3 下结论「`rollout` 会联网」→ 属判据说错；届时把该格改「否」（写盘格保持「是」） |
| 14 | 主卡 `:124`「各仓 pushurl」与 G3「各仓宿主」措辞不一致（P3-A6 残留） | P3 | 本机 4 仓 × 2 去重宿主，`10` 这个数仍对 | 四仓任一仓两条 pushurl 同宿主或缺 `.git` → 实际次数 < 8，须按去重宿主重写该句 |
| 15 | 门禁用 `errors="replace"` 读文件、`plugin.json` 无 try（坏编码静默变 `�`；解析失败崩栈） | P3（P3-3） | 本包 11 个文本文件全 UTF-8 可解码、全 LF 无 BOM（首轮 §3.2 复核）；JSON 1/1 有效 | 换机 / 换编码环境验包时，坏编码会被静默吞掉而不是判红 |
| 16 | `boot.py` 无参数静默 exit 0，卡 §0 未记载该行为 | P3（P3-5） | 只在「忘了给参数」这一种误用下出现 | 用户可能误以为「已执行完毕」→ 卡 §0 补一句即可 |
| 17 | `04-门禁/` 两处证据头字节/哈希漂移（`门禁运行记录.md:6` 写 15,554 B，实件现为 16,394 B） | P2（P2-A5 未修） | 正文 34 行输出与实跑**逐字全等**，读数仍有效；不影响本阶段（我按 zip 实测） | 按 `变异自证记录.md` §9-2 哈希表做打包核对 → 会对不上（`打包记录.md` §4 已改用 PATCH-02 值，未受影响） |
| 18 | 包内无 `CHANGELOG`（P3-1） | P3 | agent 型标准目录树不含 CHANGELOG；本阶段以 `08-版本/CHANGELOG.md` 作为**包外版本记录**产出 | 进市场或分发给协作者 → 须随包携带，并把 `version` 变更纪律写进包内 |
| 19 | 交付清单漏登记包外构建脚本 `03-源码/_tools/make_avatar.py`（P3-2） | P3 | 它**不在 zip 内**、不参与 12 文件口径（门禁 2.2 会当场判红） | 换机复现头像时须知道这个脚本存在（单色 `#1F6F6B`、无绝对路径、无 emoji） |
| 20 | `author` 含真实 Gitee 账号与邮箱（P2-8） | P2（已裁决） | 主理人 2026-12-08 裁决**保留**：公开的开源提交身份，自用包不发布市场；`author.email` 本身是标准 §1.2 必填字段 | **发布市场前**须重过脱敏门（换团队邮箱或 `<占位邮箱>`） |
| 21 | 无发布记录 / 一键回滚实件 | P1（对落位而言） | 本阶段**未落位**，`06-打包` 只出 zip 且 `06-打包` 打包前为空（无旧版可备、无注册表可改） | 落位那一刻必须同时产出 `发布记录.md`，含备份绝对路径 + `mv -n` 回滚命令 + 落位后复跑门禁 exit 0 |

---

## 8. 遗留项与本轮局限

### 8.1 遗留项（需下游或用户动作）

| # | 遗留项 | 归属 | 何时办 |
|---|---|---|---|
| 1 | **A1 三例实装试用**（含 `@` 平台解析、卡加载） | 用户决定 → 主理人执行 | 落位前（或落位后首日）**必办**；未办之前不得宣称「装得上、跑得动」 |
| 2 | 发布记录 + 一键回滚命令落成可执行文件 | 落位阶段 | 与落位同一步 |
| 3 | `boot.py:117` 补 `timeout=300` | 源包维护（下个版本） | 落位后首个网络类命令挂死即提级 |
| 4 | 卡内快照数字加时效声明（#11） | 源包维护 | 下个版本，或源仓数据变更时 |
| 5 | 责任主体 / 问责路径 / 退出策略声明（#12） | 主理人 | 决定发布市场前 |
| 6 | `04-门禁/` 证据头字节与哈希同步到现值（#17） | 源包维护/记录维护 | 下次动 `04-门禁/` 时 |
| 7 | 主卡 `:124` 措辞与 G3 对齐（#14） | 源包维护 | 下次改卡时（注意卡 12,456/18,000，有余量） |

### 8.2 本轮局限（明确划界，不掩盖）

1. **没验平台运行时**：包未装进 `~/.workbuddy/plugins/`，`@` 解析、卡注入、头像渲染、`quickPrompts` 注入**全部未取证**。本清单所有绿都是**包层与脚本层**的绿。
2. **A1 / A4 的会话层未验**：A4 只在 `highrisk_guard.py` 上证明了「一句总括授权判红」，**没有**证明模型在对话里真会停下来问。
3. **`capabilities --check` 26 FAIL 未由我重跑**：属已知外部红（`REQUIREMENTS.md` §6.3 裁决不在本 run 修），采信首轮审计 §4.3 与第三轮 §5.3 的复跑读数。
4. **`parity drift 75` 未核**：主理人明令不复用 `tools/gate/agent_parity.py`，源仓既有红与本包无关。
5. **`python -m agent hosts` 未由我跑**：跑它即发起 10 次出网，与包内「无外发默认」原则冲突；该数字采信审计运行侧读数（引证，非自证）。
6. **`boot.py` 的 exit 3（前置不满足）与 exit 12（数据面缺失）未复跑**：需构造 fixture 或动源仓，首轮审计已由 fixture 取证（10/12 命中），本轮不重开。
7. **8.2 解析正则鲁棒性、G3「写盘」列逐行、G3 之外三张表的内容**未重审（首轮已核，内容未变——12/12 哈希全等可证「没被改」，但不等于「改对了」）。
8. **门禁项计数口径**：交付版实测 **9 道 / 26 项**（`1.1–1.9` 9 ＋ `2.1–2.3` 3 ＋ `3.1–3.4` 4 ＋ `4.1–4.2` 2 ＋ `5.1–5.2` 2 ＋ `6.1` 1 ＋ `7.1` 1 ＋ `8.1/8.2/8.3` 3 ＋ `9.1` 1）。历史读数不作依据：第二轮报告自计「22 项」（其求和漏了 `9.1` 汇总项，按输出实际为 23 项）、第三轮 25 项（补位 PATCH-01 后、尚无 8.3）。**以本阶段的 26 项为准**，26 与输出中 `[OK]` 行数（我实测 26 条）逐条对得上。
9. **成本口径**：本轮验收耗时未做秒级计时（无 `run_metrics` 采集），度量部分只给「样本不足，不出趋势」的结论，不编造数字。

---

## 9. 结论

### 放行判定：**有条件 Go**

**Go 的部分（已取证）**：交付物本体 12/12 指纹全等、包层门禁 9 道 26 项全绿、三条负向对照（无 `AGENT_REPOS_ROOT` / 能力目录摘条 / 豁免显式 `[SKIP]`）与两条变异（3.4 大写变体、8.3 竖线注入）全部按预期判红或显式豁免（门禁有牙）、P0 经三轮复验清零、标准 §5 十条 10/10 PASS、R1–R8 已实现、A2/A3/A5 已验、版本单一真源成立。

**条件（逐条写条件与归属）**：

| # | 条件 | 归属 | 满足判据 |
|---|---|---|---|
| C1 | 落位前（或落位后首日）执行 A1 三例实装试用，留痕「三例行为 + `@` 是否被解析 + 卡是否加载」 | 用户 → 主理人执行 | 三例各留「命令行 + 退出码 + 平台回显」；`@` 解析结论明确写「解析 / 不解析」（不解析则走降级三步，且第 2 步必须落笔） |
| C2 | 落位时同步产出 `发布记录.md`，含备份绝对路径 + 一键回滚命令 + 落位后复跑门禁 exit 0 | 落位执行人 | 回滚命令能直接粘贴执行；落位副本 `gate_selfcheck.py` exit 0 |
| C3 | 落位目录名必须为 `four-repo-control`（zip 是根相对路径，不带外层包裹） | 落位执行人 | 解压后 `plugin.json` 的 `name` == 目录名 == `plugin`；否则 1.2/2.2 当场假红（打包记录 §9 已踩过） |
| C4 | 包内任何文本改动 → 全量重打 + 复跑门禁，禁止在 zip 上补丁 | 源包维护 | 重打后 12/12 指纹表更新，`README` CR=0、`g3` ≤2,000 |
| C5 | 对外表述纪律：未跑 A1 前，交付话术只能是「包层与脚本层验收通过」，不得写「已装可用 / 可上线」 | 主理人 | 任何对外文案中不出现「已验证安装」「运行时通过」类表述 |

**建议结论（仅供主理人裁决）：可放行（落位），但须按 C1–C5 执行；C1 未完成前，本清单一切绿不得被引述为运行时可用。**

---

## 附 A · 本阶段命令与退出码留痕（可复跑）

```text
# ① 交付 zip 指纹
$ sha256sum four-repo-control-1.0.0.zip
be73efc72fb65d0f478f286c96d72672c084255567caefc1adfb06af1e97abf4   （31,363 B / 12 条目）

# ② 解压副本 vs 源目录（独立实现，非打包脚本）
src files 12 | zip files 12 | 不符文件数 = 0 | 源总字节 56002 = 解压总字节 56002

# ③ 门禁主跑（解压副本；源目录副本读数一致）
$ cd <副本>/four-repo-control && AGENT_REPOS_ROOT=<REPOS_ROOT> python scripts/gate_selfcheck.py
GATE_EXIT=0   [OK] 26 / [FAIL] 0

# ④ 负向对照
$ env -u AGENT_REPOS_ROOT python scripts/gate_selfcheck.py                       EXIT=1  [FAIL] 7.1
$ env -u AGENT_REPOS_ROOT python scripts/gate_selfcheck.py --skip-capability-crosscheck  EXIT=0  [SKIP] 7.1
$ AGENT_REPOS_ROOT=<fixture 摘 id: cdp> python scripts/gate_selfcheck.py          EXIT=1  missing_g1=['cdp'] agent=19

# ⑤ 变异（临时副本，原包零写入，跑完即删）
M1 boot.py := open("ROUTES.YAML","w")     EXIT=1  [FAIL] 3.4 B2 got ['boot.py']
M2 g3 flow 行塞半角竖线                    EXIT=1  [FAIL] 8.3 rows parsed=19 dropped=['flow=5格']

# ⑥ boot 两档
$ cd <REPOS_ROOT>/agent && python <副本>/scripts/boot.py --version                   EXIT=0  INTERPRETER=… / REPOS_ROOT=<REPOS_ROOT> / agent:0
$ cd /tmp && python <副本>/scripts/boot.py --version                             EXIT=11 [boot][RED] 仓根三层解析全失败

# ⑦ G5 六用例
check "都确认了"=1 | check "1"=0 | plan agent=0 | plan C:/Windows=3 | bogus=2 | postcheck=0（IN_SYNC）

# ⑧ 标准十条独立复算
PASS=10 FAIL=0

# ⑨ 独立静态扫描
盘符/绝对路径 0 | @ 17 / BROKEN 0 | g1 20 == g3 20 == CLI 20 | 12 文件 / 5 目录 | README CR=0 LF=77

# ⑩ 源仓只读取证
$ python -m agent --version   agent 1.3.2   EXIT=0
$ python -m agent wiring      == wiring: pass (11 边：8 ok / 3 gap / 0 fail）  EXIT=0
$ python -m agent ledger status  有据 7 / 已入账 6 / 未入账 0 / 落后 1 天      EXIT=0
（`python -m agent hosts` 刻意未跑：10 次出网）
```

## 附 B · 本清单未验清单（与 §8.2 同源，便于抽查）

`@` 平台解析 · 卡加载 · 头像渲染 · `quickPrompts` 注入 · A1 三例会话闭环 · A4 会话层对照 · `capabilities --check` 现状 · `parity drift` · `hosts` 出网次数自证 · boot exit 3/12 · 8.2 解析正则鲁棒性 · G3 写盘列逐行 · g1/g4/g5/boundary 内容重审 · 跨 Python 版本验包

---

## 附 C · 主理人落位与返修补充（2026-12-08 16:47 之后，本清单原文未改）

> 本清单 §1 的 G7 / G10 与 §9 的 C1–C5 均以「本阶段未落位」为前提写成。**落位已在 16:47 发生**，前提不再成立，此处逐条重判。本节由主理人补记，不覆盖上文任何结论。

### C.1 落位已发生（G7 / G10 前提变更）

- 包已装入 `~/.workbuddy/plugins/marketplaces/experts/plugins/four-repo-control/`（6 目录 / 12 文件，与源目录逐文件 sha256 全等，落位后门禁 exit 0 / 26 项）
- 已登记进 `marketplace.json`：19 → 20 条，原 19 条全保留
- 详见 `07-放行/发布记录.md`（含三条可执行回滚命令）

**G10（回滚无实件）已补件**：`发布记录.md` §四 给出 `mv -n` + 恢复索引 + 重启三步。

### C.2 C1–C5 逐条重判

| 条件 | 原状态 | 重判 |
|---|---|---|
| C1 落位前/首日跑 A1 三例并留痕 | 未执行 | **结构层已验**（落位完整性、字节全等、门禁、JSON 可解析、卡与头像可达）；**运行时未验**（`@` 平台解析、卡加载、三例闭环）。需用户重启后真实对话一次 |
| C2 落位同步出 `发布记录.md` 含可执行 `mv -n` 回滚 | 未做 | **已完成**，见 `发布记录.md` |
| C3 落位目录必须叫 `four-repo-control` | 未落位 | **已遵守**，落位目录名正确 |
| C4 任何文本改动全量重打、禁在 zip 上补丁 | 未落位 | **已遵守**：返修改 3 个包内文件后全量重打（新 zip 31,981 B / sha256 `e506ff26…`），旧 zip 备份在 `06-打包/_bak-20261208-164705/`，旧安装备份在 `plugins/four-repo-control.bak-20261208-164710/` |
| C5 未跑 A1 前不得称「已装可用/可上线」 | 生效 | **仍然生效**。当前准确表述是「包层与脚本层验收通过，已落位，运行时行为未取证」 |

### C.3 R9 缺口已修（原判「部分实现」）

清单指出卡片与 README 写死「26 FAIL / 39 通过 / drift 75」且无时效声明。已修：

| 位置 | 改法 |
|---|---|
| 主卡 §1 B5、§2 第 3 条、§6 第 4 条 | 三处均加「2026-12-08 取证快照，会漂移，判红绿一律以当场实跑为准」 |
| README「已知外部红」节 | 改为指针式，不再重复具体数字（该文件余量仅 52 B），数字统一由主卡承载 |
| 主卡 §4 硬禁令 | 「各仓 pushurl」→「各仓去重宿主」（验收 P3：`hosts.py:126-133` 按宿主去重，不是按 pushurl 条数） |

### C.4 验收建议项已修（boot 转发无超时）

`scripts/boot.py` 原为裸转发 `subprocess.run(...)`，无 timeout —— `ai` / `cdp` / `hosts` 挂死会无限等待。已改为支持 `BOOT_FORWARD_TIMEOUT=<秒>`：

| 场景 | 实测 |
|---|---|
| 正常转发（不设变量） | `agent:0`，exit 0 |
| `BOOT_FORWARD_TIMEOUT=0.001 --version` | `boot:13`，exit 13 |
| `BOOT_FORWARD_TIMEOUT=abc` | exit 12（值非法） |

**没有硬编码超时**：`flow` / `guide run --full` 属长任务，写死超时会误杀。默认不限，需要时由调用方设。

### C.5 版本号保持不变

仍为 `1.0.0`。首发当日、从未对外发布、用户环境装的也是同日版本，无历史版本需要区分；升版会让 CHANGELOG 与版本记录整体重写，收益为零。

### C.6 现状态一句话

**包层与脚本层验收通过、已落位、已注册；平台运行时行为（`@` 解析 / 卡加载 / 三例闭环）未取证，首次真实对话后需回填 A1 结论。**
