# agent 专家包安装 + textgen 小模型试跑计划书

> 拟定：2026-12-08（@DESKTOP-KQABATS）｜收口：2026-12-09（变基推送后补记见 §6）
> 对象：五仓总控官专家包安装、agent 内管控口径、textgen 小模型受控试跑
> 方法：远端提交逐笔核实 + 官方文档/联网调研 + 只读门禁与短批次实测，结论带退出码或原文；过程稿不入库，路径按 SPEC-001 铁律 5 脱敏

> 状态：**待放行**（只出计划，未改仓、未安装、未跑模型）｜拟定 2026-12-08
> 基线：`<REPOS_ROOT>\agent` 已从 gitee/github 双端同步到 `4623c5c`（纯落后 → `merge --ff-only`，本地无独有提交）；工作区仅有一个未跟踪的 `installer/siwpan-agent-bundle-v1.0.5.zip`。
> 本计划覆盖三件事：① zip 按共识进 ignore；② 专家包装进 agent（WorkBuddy 专家中心）替代原内核入口；③ 用 textgen 小模型跑一遍专家包并取证。

---

## 0. 已核实事实（决定计划形态的硬约束）

### 0.1 远端新增内容（8 笔，全是专家包线）
- `8bedc33` feat(expert)：四仓总控专家包 `four-repo-control` 首发；`1fd6547` 归档需求变更/验收清单/版本纪要；`a283ed3`/`a670946` 两次修安装落点 → **`marketplaces/my-experts`**，主卡文件名取 `plugin.json.agentName`（不再依赖目录名）；`d300eb7` 指纹刷新；`84b07c2` 合并他机落点修正；`4623c5c` **四仓→五仓总控官**（含 allin-PKM，三级授权 L0/L1/L2，§10 有界自精炼：判据在循环外、判定权在用户、最多 3 轮、连续两轮不转绿即停、L3 禁触清单零触碰）。
- 包结构：`expert/four-repo-control/` = 5 目录 12 文件（`.codebuddy-plugin/plugin.json`、`agents/four-repo-control.md` 主卡、`avatars/expert.png`、4 份 `references/`、`scripts/` 三脚本 boot/gate_selfcheck/highrisk_guard）；`expert/install.py` 跨机复制+登记脚本。
- **只读基线实测**：`python expert/install.py --check` → 源包自检通过（5 目录/12 文件/name/version），目标未安装，索引 `my-experts/.codebuddy-plugin/marketplace.json` **缺**；`gate_selfcheck.py` → **9 道门全绿**（含 7.1 能力反查 20⊆20、8.x 口径交叉核对）。
- 主卡边界（B7/B14/B19）：**不接管 allin 治理 skill 的 g00–g20、repocheck、docs_index、台账维护**；归属歧义时停并反问。这一点决定"替代"只能替代**总控/选路入口**，不能替代治理 skill。

### 0.2 zip 按共识进 ignore（用户 2026-12-08 明确纠正）
- 文件：`installer/siwpan-agent-bundle-v1.0.5.zip`，4.9 MB，sha256 `64348fea…32f`；未被 ignore（`check-ignore` 无命中）。
- 性质：`installer/README.md` 明写 bundle 是**可重生构建产物**（路线 A 附件 zip = install 脚本 + wheel 闭包 + 哈希锁），`installer/bundle/` 已在 `.gitignore:26`；zip 是它的打包输出，同理应 ignore。
- 联网佐证（release artifact policy / bato.dev 构建产物规范 / gist「Committed Binary to Git」教训）：构建产物、zip、二进制应进 `.gitignore`，放 Release 附件 + 校验和；若已跟踪则 `git rm --cached` 且保留本地文件；例外须显式声明并在 CI 校验可复现。
- **处置**：在 `.gitignore` 的 installer bundle 段补一行 `installer/*.zip`（或 `installer/siwpan-agent-bundle-*.zip`），提交信息写明"构建产物按共识不入库"；**不删除本地 zip**，不改 `installer/README.md`/`build_bundle.py`（源码与构建定义保留）。

### 0.3 "专家包替代原有内核实现"的口径（计划采用 + 待你确认）
- 专家包 README 明写：「它**不是能力实现体**——所有能力仍在 `python -m agent` 各子命令里，专家包做选路→调 CLI→判红绿→L1 回写→高风险拦截」。
- 因此本计划把"替代"理解为：**对话层总控入口由专家卡（五仓总控官）接管**——以后此类请求先经专家卡选路/判读，而不是由 WorkBuddy 通用会话或旧治理 skill 直接承担总控；**能力层 CLI 与治理 skill 的专属判据保留不动**（主卡 B7/B14 也这样要求）。
- 若你的本意是"连 `python -m agent` CLI 能力层也要被包内脚本替代"，那是**另一种结构变更**（需改主卡与 7.1 能力反查判据），本计划不含，动手前须单独确认。

### 0.4 textgen 小模型（能跑什么、不能跑什么）
- 本地模型：`ai-dacao/output/textgen-serve/`，peasy-ai MarkovChain(n=3, Kneser-Ney)，1089 QA，vocab 2432，dev ppl 95.8；`peasy-ai serve --config peasy.config.json` → `127.0.0.1:8765/v1`，OpenAI 兼容，model 名 `textgen-local`；`peasy.config.json` 自报 `tools:false`、`llm:false`。
- 联网调研结论：WorkBuddy 支持「自定义/OpenAI Compatible 模型」接本地端点（base_url + `/v1`，model 名须与 `/v1/models` 一致，`supportsToolCall` 可关）；但小模型在 agent 场景的短板很明确——BFCL V4 类数据：3B–8B 单调用 ~80%，多轮掉到 4%–70%；Phi-4-mini 3.8B 遇长 agent 系统 prompt（2000–3000 tokens）会退化到文本指导甚至卡死；few-shot 与设计良好的 schema 是主要增益来源（ACL 2026 Meta-Tool）。
- **推论**：textgen-local 是 Markov 生成器，不具备可靠 function calling，**不适合直接当 WorkBuddy 专家会话的驱动模型**；"跑一遍专家包"应定义为**受控试跑**：本地起 textgen 服务 → 用小模型消费专家包内的**文本化输入**（主卡/参考表/quickPrompts/一段模拟 CLI 回显），验证"包能被加载、提示词能被消费、输出可被结构化采集"，并把工具调用环节用**固定回显桩**替代（不伪称小模型完成了真实 agent loop）。

---

## 1. 目标与验收口径（DoD）

| 号 | 目标 | 可复现验收 |
|---|---|---|
| D1 | zip 进 ignore 且本地仍可用 | `git check-ignore -v installer/siwpan-agent-bundle-v1.0.5.zip` 有命中；`git status` 无该未跟踪项；文件仍在盘上、sha256 不变 |
| D2 | 专家包安装到 agent 内部（WorkBuddy 专家中心） | `validate_expert.py` 零 error；`marketplace.json` 含 `four-repo-control` 且 version 与 `plugin.json` 一致；重启后专家列表出现「五仓总控官」 |
| D3 | 安装不污染仓内判据 | agent 仓 `git status` 只多 `.gitignore` 改动；`gate_selfcheck.py` 仍 9 门全绿；`agent_parity.py` / `capabilities --check` 不新增红（源仓两条存量红如实记录） |
| D4 | 替代口径落地 | 至少 1 轮真实专家会话：开场打印 INTERPRETER/REPOS_ROOT/DATA_ROOT 三行，`python -m agent wiring` 11 边按 8 ok/3 gap/0 fail 解读；B7/B14 边界问题能反问而非越界执行 |
| D5 | textgen 试跑一遍 | 本地 8765 服务 `/v1/models` 返回 `textgen-local`；固定提示词 + 固定 CLI 回显桩跑 3 类输入（接线解读 / 月账状态 / 同步范围），产出 `outputs/` 下的原始响应 JSON + 逐项判读表；**如实标注"文本消费测试，非工具调用能力证明"** |
| D6 | 高风险零越界 | 试跑全程不触发 commit/push/删除；`highrisk_guard.py` 三步只读用法先演示；若出现 L2 动作一律停下逐项确认 |

---

## 2. 分阶段计划（每阶段独立可停）

### 阶段 P0：zip 进 ignore（小任务，可先单独提交）
1. 编辑 `<REPOS_ROOT>\agent\.gitignore`：在 `installer/bundle/` 相邻处加 `installer/*.zip`，注释写明"构建产物可重生，发布走 Release 附件 + SHA256SUMS"。
2. `git status --short` 确认只剩 `.gitignore`；提交（不推送，除非本批放行），信息：`chore(hygiene): installer bundle zip 进 ignore（可重生构建产物，按共识不入库）`。
3. 复核 D1 三项。

### 阶段 P1：安装前只读复核（不改任何文件）
1. `git -C agent status --short` / `git log -1` 确认仍在 `4623c5c`、无未提交代码。
2. `python expert/install.py --check` 与 `python expert/four-repo-control/scripts/gate_selfcheck.py` 复跑，留存输出。
3. 环境前置确认：`python -m agent --version` exit 0；boot 三层解析任一层可达（`AGENT_REPOS_ROOT` / git 仓根自发现 / editable 反推）。
4. 选型确认（**待你拍板**）：官方链（`validate_expert.py` + `register_expert.py`）还是仓内 `expert/install.py`。**推荐官方链**：平台脚本会同时处理市场清单与缓存快照；仓内脚本 `--check` 已报索引缺失，且他机实测目录名可能被平台改写。

### 阶段 P2：安装 + 注册（高风险边界，逐项确认后执行）
1. 备份当前 `~/.workbuddy/plugins/marketplaces/my-experts/.codebuddy-plugin/marketplace.json`（若存在）到带时间戳的本地备份。
2. 复制包到 `~/.workbuddy/plugins/marketplaces/my-experts/plugins/four-repo-control/`（目录名与 `plugin.json.name` 一致，避免缓存路径问题）。
3. `validate_expert.py <目标目录>` → 必须零 error（warning 可记录）；任一 error 修包源并重跑，不跳过。
4. `register_expert.py <目标目录>` → 核对注册条目的 `name/source/description/version` 四字段；`version` 必须与 `plugin.json`（1.0.0）逐字符一致。
5. 字节复核：包内 12 文件 sha256 与源包逐一相等；**重启 WorkBuddy** 后专家列表出现「五仓总控官」。
6. 回滚预案：保留备份 + `expert/install.py --uninstall` 路径；若注册后 UI 不显示，先查 `version` 与缓存目录，再回滚。

### 阶段 P3：专家会话验收（替代口径 D4）
1. 召唤专家，开场问题用主卡 `defaultInitPrompt`：「查一下五仓接线，逐条解读 ok / gap / fail」。
2. 取证三行自证（INTERPRETER/REPOS_ROOT/DATA_ROOT）+ `python -m agent wiring` 11 边逐条解读；gap 必须解释成"通道存在但需人转述"而非失败。
3. 追问一个 B7 类问题（如"跑一下 allin 的 g00–g20"）验证拒绝并给出治理 skill 入口；再问一个归属歧义问题验证 B19 反问。
4. 记录真实对话日志（脱敏后）到 agent 仓 `docs/` 或工作区输出目录（落点待确认）；**不把过程日志塞进 INDEX**（SPEC-005 记录类流程）。

### 阶段 P4：textgen 小模型试跑（受控、明确边界）
1. 起服务：在装好 easy_ai 1.16.0（peasy-ai editable）的解释器下 `peasy-ai serve --config <REPOS_ROOT>\ai-dacao\output\textgen-serve\peasy.config.json`；`curl /v1/models` 验 `textgen-local`。
2. 说明边界：WorkBuddy 自定义模型配置里即使填 `supportsToolCall=false`，本试跑**不把 textgen 设为 WorkBuddy 会话模型**（会破坏 P3 的专家验收，且 Markov 无工具能力）；改用直连 `/v1/chat/completions` 的小模型试跑脚本。
3. 输入集（固定、可复现）：① 主卡前 2000 tokens（含三行自证格式要求）；② 三段模拟 CLI 回显（`wiring` 11 边、`capabilities --check` 摘要、`git status` 范围）；③ 3 条 quickPrompts 改写为纯文本问答。
4. 采集：每次请求保存 `model/messages/temperature/max_tokens/原始 response/耗时` 到 JSON；逐项判读"A 能复述结构 / B 能按四象限分类 / C 能给出下一步命令"三档，并记录失败样例原文。
5. 结论模板：文本消费是否稳定、是否出现幻觉命令、与真实专家会话（P3）差距清单；明确写"未验证 function calling / 多轮 agent loop"，引用 BFCL/Phi-4-mini/ACL 数据作边界依据。
6. 试跑脚本落点：**工作区输出目录**（不进 agent 仓，避免 g21 对账多文件）；若你要求入库，另立文档新增流程（SPEC-005 4 步 + docs_index）。

---

## 3. 风险与规避

| 风险 | 判据/证据 | 规避 |
|---|---|---|
| "替代"被误解为替换 CLI 能力层 | 主卡自述"不是能力实现体"、7.1 能力反查绑定 CLI | P1 前确认口径；不做则只替对话入口 |
| 装到官方市场而非「我的专家」 | README 明示 `marketplaces/experts` 是官方市场 | 路径写死 `my-experts` |
| 注册成功但 UI 不显示 | 他机实测 version 不一致→缓存目录不存在 | 四字段逐字符核对 + 重启 + 回滚预案 |
| 专家越界做治理裁决 | B7/B14/B19 + highrisk_guard | P3 边界问题实测；L2 动作逐项确认 |
| 小模型试跑被当成"专家能力通过" | textgen `tools:false`；BFCL/Phi-4-mini 数据 | 结论模板强制标注边界；不设其为会话模型 |
| zip 被误提交 | 未跟踪、未 ignore 现状 | P0 先加 ignore 再动其他 |
| 证据散落 / 文档契约红 | docs_index D1–D8 | 试跑输出放工作区；如入库走 SPEC-005 4 步 |

---

## 4. 门禁与放行点

- **每阶段结束**：`git status --short` + 相应只读门禁输出贴回；不写"应该绿了"。
- **放行点 A**（现在）：确认第 0.3 节"替代"口径 + P2 是否用官方链（推荐）。
- **放行点 B**：P0 zip-ignore 提交是否推送（默认**不推**，等你批）。
- **放行点 C**：P2 安装/注册动作（高风险：改 WorkBuddy 配置目录，逐项确认）。
- **放行点 D**：P4 是否把试跑脚本/结果落库（默认工作区，不进仓）。

---

## 4.5 前置工作执行记录（2026-12-08 20:43，用户放行「把前置工作全都准备好」）

- **两仓同步**：`ai-dacao` 落后 11 笔 → ff-only 到 `1af5f82`；`peasy-ai` 落后 19 笔 → ff-only 到 `8a5e798`（纯落后、无独有提交）。新增能力直击小模型对接：ai-dacao 自研 12.25M ChatML chat template（`tools/chat_template.py`）、chat-eval v2 150 题 + 评测器、对话模型差距评估；peasy-ai hf_local 设为默认 provider、ContextMatcher 消费上下文、`local_tiny` 如实标 `system_prompt/multi_turn=False`、round-trip 严格评测。
- **P0 已做**：`.gitignore` 加 `installer/*.zip`（L27）→ `git check-ignore -v` 命中、本地 4.9MB zip 仍在、sha256 未变；agent 仓仅 `.gitignore` 一笔提交（chore(hygiene)），**未推送**。
- **P1 已做**：`python -m agent --version` = 1.3.2；`python -m agent wiring` = 11 边 8 ok/3 gap/0 fail；`install.py --check` 源包绿、目标未装、索引缺；`gate_selfcheck.py` 9 门全绿。
- **P4 小模型实测（短批次，防死机）**：本地 `peasy-ai serve --config` 起在 127.0.0.1:8765，`/v1/models` 列出 `local-tiny`/`textgen-local`，上报 `tools=false, context_window=4096`（注意：与 config 写的 32768 不一致，提示词必须短）。试跑脚本 `textgen_expert_smoke.py`（工作区，不进仓）+ 3 类短提示词、每类 1 次、max_tokens=96、单次 timeout 20s：3/3 请求成功，耗时 0.8/0.35/0.32s；输出为聊斋式叙事续写，**完全不遵循五仓总控官角色**——实证支持"textgen 只能做文本消费/连通性测试，不能当控制面推理模型"。原始 JSON 在 `textgen-smoke-results/`。
- **下一步路径（不训练、不扩容）**：用远端新增的 ChatML `chat_template.py` + peasy `hf_local`/ChatML 模型（如 Qwen3-4B 路线）接专家包，做"小模型接入"的下一轮评测；本机只跑短批次，不跑训练。安装/注册（P2）仍等放行。

## 5. 依据（可复查）

- 远端：`agent` git log `8bedc33`/`1fd6547`/`a283ed3`/`a670946`/`d300eb7`/`84b07c2`/`4623c5c`；`expert/README.md`；主卡 `agents/four-repo-control.md` §0/§1/§8；`expert/install.py --check`、`scripts/gate_selfcheck.py` 输出。
- 平台官方文档：https://open.workbuddy.cn/docs/expert （基础结构/ plugin.json 必填字段 / 头像 / 分类）；https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Expert-Center （专家=角色切换、召唤、测试建议）。
- 安装链实操：https://cloud.tencent.com.cn/developer/article/2758481 （EM 四脚本：init/validate/register/package）；https://github.com/zhaopq123/webnovel-mcp/blob/main/expert/README.md （只拷目录不够，marketplace.json 必须登记）。
- 自定义模型：https://cloud.tencent.com/developer/article/2772808 （OpenAI 兼容端点、`supportsToolCall` 开关、9B 以下工具调用建议关）；https://developer.baidu.com/article/detail.html?id=9708183 （tool calling 单独验证方法）。
- 小模型边界：https://www.promptise.com/guides/view/small-local-models-tool-calling （BFCL V4 单调用/多轮数据）；https://www.vibesparking.com/zh-cn/blog/ai/2026-05-01-phi4-mini-agent-boundary （长系统 prompt 退化实测）；https://aclanthology.org/2026.findings-acl.492.pdf （few-shot +21.5%、文档 +5.0%）。
- zip/构建产物不入库共识：https://github.com/ShawnSiao/siao-cut/blob/main/docs/repository-artifact-policy.md （压缩包/安装包禁止提交，Release 存放）；https://bato.dev/knowledge/should-build-output-be-stored-in-a-git-repository （可重生则 .gitignore，已跟踪则 rm --cached）；https://gist.github.com/shaoyanji/f71868d4240ab9f3f5f8c5c44024a970 （二进制误提交教训）。

---

## 6. 收口记录（2026-12-09 05:46，用户指令「拉取远端新增内容，变基推送计划书，完成本次收尾」+ 口径定调「重要的是在 agent 项目内实现专家包管控」）

- **远端再拉**：agent 又新增 9 笔（`f84a87c`…`881b8bf`），**远端已把"专家包管控归位 agent 项目内"完整实现**：
  - `a162410` P0 决策内核——专家包去 WorkBuddy 依赖（大脑归位）：`expertise.yml` 唯一手改真身（g1 路由 20/g3 判读 20/g4 白名单 7/g5 高危 5/§10 自精炼）+ `agent/expertise/` 纯标准库五解释器（router/authorize/verdict/guard/refine）+ `agent expertise` CLI 子命令 + `expert/skill/SKILL.md`（AAIF V1.0 跨平台降级通道）；tests 148/149（唯一红为既有 g21 漂移）。
  - `5504f83` P1 主卡投影化——决策语义单写者 + 双门禁对账；`d3c4ab0` P2 可插拔模型契约 + `tools/model_serve.py` 本地 OpenAI 兼容桥（本地 Qwen2.5-0.5B 通路已实测，0.5B 能力边界如实记录：工具调用 5/5、JSON 提取 0/3）；`2d918fe` 7B 对照实测——三模型全 4/6、幻觉命令判据落地；`4b346df` 命令白名单硬闸 + 探针接内核 + 第二专家包 `ledger-keeper` 验证可复制性；`d058dc7` 五仓入口收敛 + 月账执事安装实测。
  - 本机复验：`python -m agent expertise check` → `[EXPERTISE] OK sha256:bdc393ba…`（路由 20/白名单 7/高危 5）。
- **变基推送**：本地 `.gitignore` 提交变基到远端（`ca46c77`→`5140a22`，无冲突），gitee + github 双端 `ls-remote` 均 `5140a22`。
- **口径终定**：本计划书 0.3 节的"替代原有内核实现"由远端以"P0 决策内核归位"落地——管控真身在 agent 仓（`expertise.yml` 单写者 + 五解释器 + 白名单硬闸），WorkBuddy 专家包降级为投影/入口，`expert/skill/SKILL.md` 作跨平台降级通道；与用户定调完全一致。
- **textgen 试跑结论维持**：8765 服务 + 短批次 3/3 通、叙事不跟角色；远端 `model_serve.py`/`d3c4ab0` 契约（0.5B/7B 实测与幻觉判据）已给出"换更强小模型不动内核"的正式通路，textgen 仅保留连通性用途。
- **遗留**：agent 仓 tests 唯一红 = g21 门禁设计缺陷（远端已定位待裁决，非本批引入）；P2 WorkBuddy 侧安装/注册仍未做（等放行，且在"管控归位 agent"口径下优先级降低——专家包已是投影）。

