# expert · WorkBuddy 专家包

本目录放 `agent` 的 **WorkBuddy 对话层**。它不是能力实现体——所有能力仍在 `python -m agent` 的各子命令里，专家包做「选路 → 调 CLI → 判红绿 → L1 本地回写 → 高风险拦截」。

| 目录 | 内容 |
|---|---|
| `four-repo-control/` | 专家包本体（5 目录 12 文件，单 agent 型） |
| `install.py` | 跨机安装脚本（复制 + 登记市场索引 + 字节复核） |

## 前置条件（跨机必读）

专家包能在任何一台装了 WorkBuddy 的机器上**加载**，但能否**干活**取决于目标机的 CLI 环境：

| 目标机状态 | 实际表现 |
|---|---|
| 五仓在 + agent 已 editable 安装（`pip install -e .`） | 直接可用，`boot.py` 走 L3 反推找到仓根 |
| 五仓在 + `uv tool install siwpan-agent`（非 editable） | **必须设 `AGENT_REPOS_ROOT`**，否则 `boot` 反推不到仓根 |
| 只装了专家包、CLI 没装 | 能加载，一问就 `boot:11` 报红并给安装指引——fail-loud，不会假装能跑 |

`boot.py` 的三层解析：`AGENT_REPOS_ROOT` → git 仓根自发现 → editable 反推。三层全失败就报红退出，**不会退回到 PATH 上的裸 `python`**（受管解释器通常没装这个包）。

## 安装

```bash
# 在 agent 仓根执行
python expert/install.py --check      # 先看：源包自检 + 目标状态 + 索引是否登记
python expert/install.py              # 安装并登记
python expert/install.py --force      # 目标已存在时覆盖（旧版自动备份）
python expert/install.py --uninstall  # 移走包并回滚索引登记
```

装完**重启 WorkBuddy**，专家列表里出现「五仓总控官」。

退出码：`0` 成功 / `1` 找不到 WorkBuddy 插件目录 / `2` 复制或字节校验失败 / `3` 索引登记失败 / `4` 已存在需 `--force`。

### 官方安装方式（推荐，与平台同口径）

平台自带 `expert-manager` 技能，四个脚本从建到注册一条链。落点必须是
`marketplaces/my-experts`——那是「我的专家」市场；`marketplaces/experts` 是官方市场，别放那里。

```bash
EM=~/.workbuddy/plugins/cache/workbuddy-builtin/skill-expert-manager/<版本>/scripts

# 1) 先校验（必须零 error；warning 可接受）
python "$EM/validate_expert.py" ~/.workbuddy/plugins/marketplaces/my-experts/plugins/four-repo-control

# 2) 再注册 —— 不做这步，装了也看不见
python "$EM/register_expert.py" ~/.workbuddy/plugins/marketplaces/my-experts/plugins/four-repo-control

# 3) 重启 WorkBuddy
```

`register_expert.py` 会写 `my-experts/.codebuddy-plugin/marketplace.json`，条目含
`name` / `source` / `description` / `version` 四个字段；`version` 与 `plugin.json` 不一致时
平台会去一个不存在的缓存目录找包，表象是「注册成功但列表里没有」。

### 手动安装（脚本跑不通时）

```bash

# 1) 复制到「我的专家」目录（目录名必须是 four-repo-control）
cp -r expert/four-repo-control ~/.workbuddy/plugins/marketplaces/my-experts/plugins/

# 2) 在 ~/.workbuddy/plugins/marketplaces/my-experts/.codebuddy-plugin/marketplace.json
#    的 plugins 数组里加一条（version 必填，与 plugin.json 一致）

{"name": "four-repo-control", "source": "./plugins/four-repo-control",
 "version": "1.1.0",
 "description": "五仓总控对话入口：判任务类型选路，经 CLI 按退出码报红绿，本地幂等回写，高风险动作逐项拦截。"}

# 3) 重启 WorkBuddy
```

**目录名不参与判据**：门禁的主卡文件名取 `plugin.json` 的 `agentName`，包目录被平台改成
`my-<name>` 也能跑。但目录名与 `plugin.json.name` 一致时最不容易踩坑。

## 首次验证

重启后切到「五仓总控官」，问：

> 查一下五仓接线，逐条解读 ok / gap / fail

这一句同时验三件事：启动自证有没有打印解释器与仓根、`wiring` 的 11 条边怎么解读、卡内 `@` 引用平台认不认。

期望表现：先输出 `INTERPRETER` / `REPOS_ROOT` / `DATA_ROOT` 三行，再跑 `python -m agent wiring`，然后逐条说 11 条边（8 ok / 3 gap / 0 fail），gap 要解释成「通道存在但需人转述」而不是失败。

## 已知限制

- **运行时行为未取证**：包层与脚本层已过 9 道 26 项门禁，但「专家卡被平台加载后能否解析 `@` 引用」「三例会话是否按契约走」需要真实对话验证，尚无记录
- **`hosts` 是外发**：每次执行发起 10 次出网（8×`git ls-remote` 各仓去重宿主 + 2×pypi.org），须先告知并获确认
- **源仓两条既有红**：`capabilities --check` 有 fingerprint 漂移、`agent_parity.py` 有台账 drift。本包不修源仓数据、不复用 parity 校验，只如实披露

## 边界：与 `allin-governance-agent` skill 分工

| 请求 | 归谁 |
|---|---|
| 「跑门禁」指 allin 的 `g00–g20` / `check:governance` / `docs_index` | 治理 skill |
| 「跑门禁」指 `python -m agent check` / `capabilities --check` | 本专家 |
| 「推一下」推 allin 治理仓并走发版 | 治理 skill |
| 「推一下」推五仓待提交改动 | 本专家（四步拦截） |
| 「查接线」`wiring` 11 边 | 本专家 |

歧义时本专家应反问一句，不猜。

## 安装落点

专家包源码放 `expert/four-repo-control/`，安装落点是 WorkBuddy 的 plugins 目录；标准 SKILL 投影在 `expert/skill/`（跨平台、不依赖 WorkBuddy）。**不进 `.workbuddy/skills/`**——那是治理 skill 真身目录，投放会触发 g21 对账红（E107）。

## 为什么源码不进 `.workbuddy/skills/`

`tools/gate/agent_parity.py` 的 skill 真身取 **agent ∪ allin 两仓 `.workbuddy/skills/` 的并集**，往那里多放一个目录会直接让 g21 对账多一条红（E107）。专家包的源码放 `expert/`，**安装落点**才进 WorkBuddy 的 plugins 目录，两者互不干扰。
