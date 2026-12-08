# SPEC-300 · 专家包内核化（大脑归位 / 思想统一 / 步调一致）

> 状态：P0 已批准开工（2026-12-08 全哥拍板：内核 CLI + 标准 SKILL 一起出，commit + push Gitee）。
> 本 SPEC 是决策记录与验收判据；实现细节见代码注释与 `agent/expertise/`。

## 一、全哥定调（最高口径，冲突时以本节为准）

- **大脑归位**：专家包长在 `agent` 上——决策内核在 agent，不在两个 AI 项目。
- **思想统一**：`peasy-ai` / `ai-dacao` 先训练出模型，再对接专家包；它们是模型供给方，不是内核所在地。
- **步调一致**：`allin` / `allin-governance` / `govrule` / `allin-PKM` / `four-repo-env` 统一走 agent 总入口。
- **终局**：自研「AI + 管理治理系统」。
- **可插拔**：模型层必须可换——默认自研小水管（`sft-system-v2`），用户可选真大模型（OpenAI 兼容端点）。换模型不换内核、不换专家包、不换治理仓。

## 二、问题诊断（2026-12-08 只读调研证据）

现状是「脑子在外、手脚在内」：

| 侧 | 位置 | 内容 | 问题 |
|---|---|---|---|
| 决策语义 | `expert/four-repo-control/agents/four-repo-control.md`（250 行）+ `references/g1·g3·g4·g5`（132 行） | 意图路由、L0–L3 定级、判读口径、只读白名单、高危拦截、有界自精炼 | 全在 markdown，**只有 WorkBuddy 解释得了**；无单测、无指纹；版本纪要自述「六处假门禁」 |
| 执行能力 | `agent/` 20 子命令 + `capabilities.yml`（69 条） | 契约/装配/桥接/门禁/事实联邦 | 确定性、fail-loud，但**不识意图** |

三处断裂：① 决策逻辑无法单测/无指纹；② 表在 markdown、目录在 yml，两套事实；③ 换平台即失效。

## 三、联网调研结论（2026-12-08，附来源）

- Agent Skills 于 **2025-12-18** 开源 V1.0 规范，**2026-10-22** 由 Anthropic 捐给 Linux 基金会旗下 **AAIF**（Agentic AI Foundation）——标准已中立化。来源：agentskills.io/specification、百度百科「SKILL.md」词条。
- 规范极简：目录内**只有 `SKILL.md` 必需**；frontmatter 必需字段仅 `name`（≤64，小写字母/数字/连字符，须与目录同名）与 `description`（≤1024）；可选 `license` / `compatibility` / `metadata` / `allowed-tools`（实验字段，**不是安全沙箱**）。目录约定 `scripts/` `references/` `assets/` 均可选。渐进披露：元数据约 100 token、正文建议 <5000 token / <500 行。来源：agentskills.io/specification 原文。
- 官方 Client Showcase 列出 VS Code、GitHub Copilot、Claude、Claude Code、ChatGPT/Codex、Gemini CLI、Cursor、OpenHands、Goose、Spring AI 等；**70+ 平台集成**。来源：agentskills.io、公众号「Agent Skills 生态更新」。
- 跨平台同步工具成熟：**skillshare**（Go 单二进制、MIT、单一源目录 + symlink、50+ 工具、支持任意 Git 主机含 Gitee、内置 prompt-injection 审计、双向 `collect`）、**Skills Manager**（Rust/Tauri、54 款工具、技能级 Git 合并）、OpenSkills（四层优先级、AGENTS.md 桥接）、skill-sync。来源：Go 语言中文网、异次元、相关公众号。
- **关键边界**：客户端「支持 Agent Skills」不代表目录、工具名、权限、可选字段完全一致；Codex 的 prompts 与 Claude Code 的 skills 格式不完全兼容，需要 wrapper。Skill 统一的是**格式与流程知识**，不统一**环境契约**（仓根解析、解释器、授权闸门、判据归因）。

**结论**：全哥「大部分 AI Skill 可跨平台通用和同步」的判断——**格式层成立，行为层有条件**。这正是分层设计的依据：Skill 只搬流程，内核管环境契约。

## 四、目标架构（三层）

```
投影层   用户 / WorkBuddy 专家包 / 标准 SKILL / CLI 自然语言入口 / 未来 IM·HTTP
             ↑ 都是「视图」，决策只有一份
决策内核   agent/expertise/
             - expertise.yml        唯一手改真身（路由 / 授权 / 判读 / 高危 / 预算 / 模型接口）
             - router/authorize/verdict/guard/refine  确定性解释器（不含表内容）
             - model adapter         可插拔：自研小水管 ⇄ OpenAI 兼容端点（换真家伙）
执行面     agent/ 20 子命令 + capabilities.yml + 五仓能力（保留不动）
```

纪律：
1. 内核**不重造能力**，只调执行面——沿用 `agent`「不持有事实、不写被治理仓」边界。
2. **真身唯一**：`expertise.yml` 是唯一手改源；WorkBuddy 主卡、g1–g5 表、标准 SKILL 都是**渲染产物**，`--check` 判漂移即 fail-loud（复用 g21 `agent_parity.py` 范式）。
3. **L2 / L3 不变**：逐项确认与禁止清单原样固化到内核，不因搬家放宽；采纳权永远在用户。
4. **模型可插拔**：决策内核不绑定任何模型；模型只经标准 OpenAI 兼容接口接入（`agent/ai_bridge.py` 已通）。

## 五、P0 范围与验收判据

全哥拍板：**A+B 一起做**——
- **B（去 WorkBuddy 依赖）**：`python -m agent expertise ...` 纯 CLI 可路由/定级/判读/拦截，无需任何平台；
- **A（标准 SKILL 降级通道）**：产出符合 agentskills.io V1.0 的 `SKILL.md`，任何兼容客户端可加载并调动内核。

验收判据（2026-12-08 P0 完成，逐条留证）：
- [x] `expertise.yml` 覆盖主卡 g1/g3/g4/g5/§10 全部决策语义——路由 20 条 / 白名单 7 项 / 高危 5 类 / 判读 20 行 / 自精炼 5 步，逐条对齐；
- [x] `agent expertise check` 做 schema 校验 + C4 交叉反查（路由目标必须真实在 `capabilities.yml` agent 组），漂移 exit 1；实测 `OK sha256:4d870e5c...`；
- [x] `agent expertise route "查一下五仓接线" --json` 在**托管纯 Python 3.13（无第三方包、无 WorkBuddy）**下跑通，输出 `wiring` + L0；
- [x] 标准 `SKILL.md` 落在 `expert/skill/SKILL.md`，frontmatter 符合 agentskills.io V1.0（name/description/license/metadata），`projection-check` 判漂移；
- [x] `tests/test_expertise.py` 18/18 绿；全仓 148/149 绿，唯一红为 g21 既有漂移（`评审委员会`/`联网工具箱` 未登记，P0 前就存在，未越界修）；
- [x] 全程不碰 L3 禁止清单；`capabilities.yml` 仅补 expertise 登记 + 重算 agent 组指纹（非 agent 组零改动）。

### 已知外部红（非 P0 引入，如实披露）

- `agent check` 的 `pkm-index fail 2`：拉取 allin-PKM 新提交（联邦 token 变更）后生成物过期，需在 allin-PKM 仓重跑 `gen_index.py --write` / `gen_federation.py --write`；属「步调一致」后续动作，不在 P0 授权范围。
- ~~g21 `agent_parity` 漂移 75~~ → **2026-12-08 已修复**，见下。

### P2 完成记录（2026-12-08）

**接口先行**（算力瓶颈：本机 torch 2.14.0+cpu、device_count=0；三机力有不逮）：
- `tools/model_serve.py`：本地 HF safetensors → OpenAI 兼容 `/v1/chat/completions`，零新增依赖、惰性加载、只绑 loopback、fail-loud；`agent ai` 零改动接入。
- `expertise.yml` model_adapter 补三档契约（本地 0.5B / 自研 sft-system-v2 / 外部真大模型）。
- 修复缺陷：`--args --write` 被 argparse 当新选项 → expertise 局部 argv 归一。

**Instruct 实测**（`reports/probe-qwen2.5-0.5b-instruct-2026-12-08.json`）：
- 6 类探针 4/6：system 2/2、multi_turn 1/1、refuse 1/1；**format 0/2**（幻觉出不存在的 `agent flood check`、裹 markdown 代码块）。
- 基模型（非 Instruct）对照：输出 `查一下五仓接线-gay -gayassistant` 重复垃圾。
- 调研证据（Agentic Weekly 2026-10-25）：0.5B 工具调用 5/5、JSON 提取 0/3；1.5B/3B 全过。
- 结论：**小模型只做自然语言入口，路由/授权/判读的确定性判定必须留内核**——F1 幻觉命令正是铁证。

**g21 判据修复**（全哥授权：「判据有问题却不改，那就等于判据失效」）：
- 根因：allin 仓 `.workbuddy/skills/` 已被 WorkBuddy 用作通用技能库（96 目录 / 仅 17 治理专项），E107「目录有台账无」产生 75 条假红。
- 修法：E107 error → **W303 warn**；漏登改由 E101（台账有锚点无）+ E103（锚点有台账无）双向锚点判据拦，仍 error；E108 死链仍 error。不写死豁免名单。
- 验证：`tests/test_g21_parity_guard.py` 4 条（基线绿 + 删锚点红 + 孤儿锚红 + selfcheck 4/4），变异测试实跑确认判据未失效。
- 全仓 **158/158 绿**（项目首次全绿）。

**训练就绪度**（ai-dacao `docs/TRAINING-READINESS-2026-12-08.md`）：两套体系（自研小模型 CPU 可跑但只验证流程 / Qwen 微调需 GPU，本机 device_count=0）；`align_pipeline --check` go=false：金标 16/300、偏好对 0/100、缺 lineage；G 盘权重路径作废。当前不自训，接口先行。

### P2 续：7B 对照实测（2026-12-08 晚）

全哥提供本地 BF16 7B（`D:\.cache\modelscope\models\Qwen--Qwen2.5-7B-Instruct`，15.2GB）。联网调研 + 本机实测试探路径见 `docs/7B-CPU-部署调研-2026-12-08.md`：
- BF16 直接加载不可行（可用内存 10.4GB < 15GB）；HF→GGUF 转换依赖多文件且需 >15GB 内存；ModelScope GGUF 下载仅 1MB/s。
- **正解**：`ollama pull qwen2.5:7b-instruct` 20MB/s、3m54s 拉完 Q4_K_M；`OLLAMA_HOST=127.0.0.1:18080` 绕开 Windows 保留端口 11383–11482；原生 `/api/chat` 绕开 Ollama 0.34.4 `/v1` 层并发超时。

**三模型对照**（`reports/model-comparison-2026-12-08.md`，同一套六类探针）：
| 模型 | 通过 | F1 接线 | F2 月账 |
|---|---|---|---|
| 0.5B | 4/6 | 幻觉 `f5` | 幻觉 `get-inbound-requests` |
| 7B | 4/6 | `query_wucang_jiexian`（自造英文名） | `local_month_bill_status`（自造英文名） |
| 8B | 4/6 | 超时 | `status`（真实但错） |

**核心结论**：模型变大改善的是**格式合规**（7B 输出合法 JSON），不是**知道有哪些命令**——三档都没输出过真实的 `wiring`/`ledger`。探针新增 `failure_kinds` 判据，自动区分 `hallucinated_command`（命令不在 capabilities.yml）与 `wrong_command`（真实但选错）；7B 两次失败均判 `hallucinated_command`。**路由白名单必须由内核读 capabilities.yml，不能让模型自由输出命令名**——这条纪律不因模型升级而放宽。

验证：`tests/test_probe_model_kernel.py` 5 条（幻觉/选错/正确/格式/白名单加载）；全仓 **163/163 绿**。


## 六、分阶段路线

| 阶段 | 内容 | 依赖 | 状态 |
|---|---|---|---|
| **P0** | 真身抽取 + 内核骨架 + CLI 入口 + 标准 SKILL | 无 | ✅ a162410 |
| **P1** | 专家包主卡改为渲染投影，双向对账门禁并入 `agent check` | P0 | ✅ 本轮 |
| P2 | 两个 AI 仓模型训好后经 model adapter 接入（思想统一） | P0 + 模型就绪 | 待模型 |
| P3 | 五仓入口统一收敛 + 第二专家包验证可复制性 | P1 | ✅ 本轮 |

### P1 完成记录（2026-12-08）

联网调研（P1 专项）结论：
- **Agent card 没有统一开放标准**：WorkBuddy `agents/*.md`、Nanika persona、Astropods RFC-3 `AGENT.md`、DSH persona 四家格式互不兼容；Astropods 明文「纯描述性、不驱动行为」。故主卡只能保留为 WorkBuddy 专有界面，不能跨平台化——**能跨平台的是 SKILL.md（P0 已出），不是主卡**。
- DSH persona 设计文档给出可借范式：模板头部固定声明不可被卡片覆盖 + 硬底线清单（工具/审批/沙箱不可覆盖）——与本项目 g5 的 L3 禁止清单同思路，验证了「平台人格不得覆盖内核判据」的分层。
- 来源：WorkBuddy 专家包创建文档（腾讯云）、Nanika PERSONA-STANDARD、Astropods RFC-3 Agent Card Spec、DSH persona 设计文档（GitHub）。

实现：
- 主卡 §1 授权三级 / §3 五步 / §5 L1 白名单 / §6 输出契约 / §7 高危+L3 / §9 停止 / §10 自精炼 → 替换为 `<!-- EXPERTISE:BEGIN/END -->` 投影段，内容由 `expertise.yml` 渲染；平台界面段（§0 启动自证、§1 身份与五仓分工、§2 擅长、§4 引用写法、§8 治理边界、§11 回写映射）保留手写。
- 原段落独有细节（L1 回写 9 行表、四张参考表、L2 命令清单、回传五项、停止升级、自精炼三护栏）已补入 `expertise.yml`，投影不丢信息。
- 渲染器新增 `render_card_segment()` / `_card_expected()` / `check_projection()` 覆盖双投影；`expertise check` 与 `agent check` 同口径判漂移（g3 陷阱 3：不许两种归因）。
- `agent check` 新增 `agent-expertise` 门禁行；裸仓无真身时跳过（同 pkm-index「无 INDEX 跳过」口径）。

验收：`tests/test_expertise.py` 22 条（含主卡漂移、marker 配对、两命令同口径）；全仓 152/153（唯一红为 P0 前既有 g21）；端到端篡改主卡 → 两命令同时判红，恢复转绿，`--write` 可修。

## 七、来源清单

- agentskills.io/specification（规范原文，WebFetch 2026-12-08）
- 百度百科「SKILL.md」「Skills」词条（AAIF 捐赠、生态数据）
- 微信公众号「Agent Skills 生态更新：从单一产品功能到跨平台开放标准」（Client Showcase、字段兼容性边界）
- 微信公众号「你的 Skill 正在失控：2026 年跨 Agent Skill 管理完全指南」（skillshare / OpenSkills / skillport 对比）
- Go 语言中文网「skillshare：一条命令同步 50 AI 编程工具 Skills」（symlink 架构、Gitee 支持）
- 异次元「Skills Manager」（54 工具、技能级 Git 合并）

### 本机实证（全哥 2026-12-08 补充）

`D:\projects\repos\ai-dacao-archive\ima\` 提供标准 SKILL 的现成样本，无需从零造轮子：

| 文件 | 实证价值 |
|---|---|
| `ima_skill/SKILL.md` | 标准 frontmatter（`name` + `description`），并带 `metadata.openclaw` / `metadata.security` 扩展位 → 证明 `metadata` 可承载平台特定契约而不破坏标准格式 |
| `ima_skill/notes/SKILL.md`、`knowledge-base/SKILL.md` | 一个 skill 下挂子 skill 的实际结构 → 降级通道可照此拆「总入口 + 子能力」 |
| `ima-skill-creator/SKILL.md` + `scripts/init_skill.py` | 本地自建 skill 创建器，模板即标准 frontmatter，内置流程型/任务型结构 → P0 产出 SKILL 的模板源 |

据此：P0 生成的标准 SKILL 采用 `name` + `description` + `metadata`（扩展位放内核入口/版本/平台），与 ima 生态同构。

### P3 完成记录（2026-12-08 夜）

**① 命令白名单硬闸**（`engine.admit_command` / `agent expertise admit`）：
- 命令名必须存在于 `capabilities.yml` agent 组，否则拒绝（exit 1）。
- 拒绝时**回传完整白名单**（业界最佳实践：拒绝 + 可自愈，非哑巴失败）。来源：DeepInspect《AI response tool-call validation》gateway 五检查（schema → tool-allowlist → argument auth → idempotency → audit）；LangChain4j `hallucinatedToolNameStrategy`；The Neural Base《Tool allowlists》。
- `route()` 也串联该硬闸：路由命中不等于命令真实存在（g1 表与 capabilities.yml 可能漂移），双保险。

**② 探针接内核链路**：`probe_model_kernel.py` 的 `judge()` 不再自维护命令清单，改为 `subprocess` 调 `agent expertise admit <cmd> --json`；报告新增 `kernel: {admitted, reason, authorization}` 与 `[kernel:xxx]` 标记。实测 7B：`query_wucang_jiexian` / `local_month_bill_status` 均被内核判 `hallucinated_command`。

**③ 第二专家包验证可复制性**（`expert/ledger-keeper/`）：
- `expertise.yml` 新增 `personas`：`four-repo-control`（scope=all）+ `ledger-keeper`（scope=[ledger,status,facts,brief,task,check]）。
- 渲染器新增 `render_persona_card` / `render_persona_manifest` / `render_persona_package`；`render_all` 与 `check_projection` 覆盖门面包，漂移即红。
- 实测产物：可见命令精确收敛 6 条、只读白名单自动过滤 3 条、决策段与 L3 清单完整继承同一真身。
- 依据：Kimi K2.6 Agent Swarm「统一内核 + 动态注入角色锚点」；AgentScope 选型表「一个智能体多种专长按需加载上下文 → Skills」。

**验证**：`tests/test_personas.py` 8 条 + `tests/test_probe_model_kernel.py` 7 条；全仓 **173/173 绿**；g21 绿；内核 check 绿。

### P3 收尾（2026-12-09 凌晨）

**① 五仓入口统一收敛**（`agent/entry.py` + `agent entry --matrix/--run`）：
- 五仓契约的 entrypoint 形态参差（`python -m` / `npm run` / 内联 `python -c` / `.html` 文档），本模块统一分类并分别处理。
- `--matrix`：一张表给出 角色 / 入口 / 可转派性 / 转派命令；不可转派的**明说原因**（不假装成功）。
- `--run`：可转派的透传执行，**退出码原样返回**；不可转派 exit 3 + 给人工入口。
- 修实测缺陷：`--repo agent --run -- ledger status` 曾拼成 `python -m agent status ledger status`。
  改为「有参数走模块派发（取 `python -m <mod>` 前缀）、无参数原样跑入口」。
- allin 的 entrypoint 是文档 → 自动补 `portal` 提示，**优先指 cordis-browser 内置门户**
  （`resources/console-ui/index.html`），源码态兜底。

**② 月账执事装进 WorkBuddy**（`expert/ledger-keeper/`）：
- `install.py` 泛化 `--package`，安装逻辑一份、包源可换（不复制脚本、不特调）。
- 修两道门禁的真缺陷：结构校验原硬编码「5 目录/12 文件」（首包数字）→ 改为校验平台硬要求
  （plugin.json 可解析、agents 路径存在、tags/quickPrompts 恰好 3 个、声明 avatar 才查文件）；
  渲染器原只给 2 tags / 1 quickPrompt → 补齐 3/3 并加 README，平台校验器 **0 warning / VALID**。
- 实测：字节复核 3 文件全等、索引 1→2 条、平台 `validate_expert.py` 判 valid。

**③ 门面收窄路由 + 按参数定级**（实测暴露的两处缺陷）：
- `route(..., persona=)` 在门面 scope 内评分，`primary` 命令加权：月账门面问「月账落了吗」
  直接落 `ledger`（全控门面仍三选一反问，两个门面共享同一份判据）。
- `verdict.arg_levels`：conditional 命令按首参定级——`ledger status` L0 / `tick` L1 / `push` L2，
  未列参数一律 L2（不许把写操作猜成只读）。此前 `ledger status` 被判 L2，属与 g21 同类的假红。
- `route` 对 conditional 命令返回 `needs_args` + `arg_options`，提示确认子命令。

**④ 浏览器控制通道**：cordis-browser 的既定设计是「CDP 不占自身主通路，留给外部自动化」——
`CORDIS_CDP_PORT` 显式开启且只监听 loopback，`npm run playwright:smoke` 用 `connectOverCDP`。
agent 侧 `agent cdp` 已存在，接的就是这条通道，不需要改浏览器设计。

**验证**：全仓 **198/198 绿**；内核 check/projection 绿；g21 绿；月账执事平台校验 VALID。

### 收口复盘（2026-12-09）

四个阶段的完成情况、两次架构纠偏、7B 对照结论、遗留清单，见
[`docs/复盘-专家包内核化-2026-12-09.md`](复盘-专家包内核化-2026-12-09.md)。

一句话结论：**P0/P1/P3 完成，P2 原义（两 AI 仓模型训练接入）待 GPU 与训练数据**；
本立项交付的能力边界已用现成模型实测钉死（三档模型 format 全 0/2 → 路由必须由内核裁决）。
