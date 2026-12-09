# agent —— 总控 / 总入口

> **定位**：agent 是这套体系的**控制面与唯一入口**。它不持有各机事实，不写被治理仓的数据，
> 也不替代 govrule 做判据；它负责**选路、编排、把需求分派给能力层、把产物交给判据层**。
>
> 这个仓独立存在，是因为 agent 逻辑此前散落在被治理仓的角落（gate 脚本、审计日志、
> 上下文文件），导致「谁在总控」随会话摇摆，事实源也被控制逻辑污染。
> **总控必须有一个唯一、可版本化、可被别仓引用的家**。

## 消费形态（三选一，2026-12-01 起三线并列）

| 形态 | 适用 | 命令 |
| --- | --- | --- |
| **PyPI / uv** | 日常消费（推荐） | 见下 |
| **离线 bundle** | 目标机无网 / 锁版交付 | Release 附件 zip + 包内 `install.ps1`（五步 fail-loud，自检不绿即安装失败） |
| **源码锚点** | 开发本机 | `python -m agent`（仓根），判据数据就近读源码 |

PyPI（发行名 `siwpan-agent`，import 包名 `agent`）：

```bash
uvx --from siwpan-agent agent --version          # 临时跑一次（跑完即弃）
uv tool install siwpan-agent                     # 常驻（按工具粒度隔离）
uv tool install "siwpan-agent==1.3.0" --force    # 锁版本 / 回滚
uv tool upgrade siwpan-agent                     # 升级
pip install siwpan-agent==1.3.0                  # pip 亦通
```

**安装态必设 `AGENT_REPOS_ROOT`**（指向四仓源码锚点根，如 `E:\projects\repos`）——
agent 的判据数据（各仓 `agent.contract.yml`、govrule `rules/`、证据与信任根）**永远在源码，
不随 wheel**；安装包只覆盖代码面。未设时回退源码并排位置（仅开发形态有效）。
对照 Ansible 的 `ANSIBLE_COLLECTIONS_PATH`：同一「数据留源码、路径用环境变量指路」模式。

安装自检三判据（应全绿，与源码形态一致）：`agent check`（五项）/ `agent wiring`
（0 fail）/ `agent capabilities --check`（63/63）。

## 四仓分工

| 仓 | 职责 | 不做什么 |
|---|---|---|
| `agent` | 总控、总入口、选路、会话编排 | 不持有机器事实、不写 registry |
| `allin` | 面向**各机事实源**：分区、月账、机器事实、项目登记 | 不做通用扫描能力、不自定义判据 |
| `allin-governance` | 面向 **allin** 的能力层：`scan --catalog`、`facts`、20 道门禁 | 不替消费仓决定人工语义 |
| `govrule` | **桥接**：判据 DSL、审批与交付、影子证据 | 不做会话编排、不持有运行时状态 |

## 总入口（选路与核对）

```bash
python -m agent entry --list                 # 被治理仓与各自入口
python -m agent entry --repo allin           # 选路到 allin 的入口
python -m agent verify                       # 核对三个仓的 agent.contract.yml
python -m agent check                        # 四仓例行判据：逐仓跑 govrule，任一 fail 即 exit 1
python -m agent check --json                 # 机读：逐仓 verdict / blocking / detail
```

`agent` **不重新实现**任何被治理仓的能力；它只读取各仓的 `agent.contract.yml` 并校验，
然后给出「该走哪个仓、哪个命令」的确定答案。

## 接线与能力盘点

```bash
python -m agent wiring                       # 四仓接线静态自检：契约/证据/目标，逐边判定
python -m agent capabilities                 # 能力目录：四仓清单（按组分栏）
python -m agent capabilities --check         # 逐条探活，死的报 FAIL（exit 1）
python -m agent capabilities --group governance   # 只查某一组
python -m agent hosts                        # 四仓在 gitee/GitHub/PyPI 的位置与拓扑缺口
python -m agent doctor                       # 各仓虚拟环境体检（委派 governance 能力）
python -m agent status                       # 链条视图：order → run → flow → receipt（只读）
```

## allin-console CDP

`agent cdp` 是 agent → allin-console 的本地控制通道：默认只读，写操作需四件套显式授权：

```bash
python -m agent cdp doctor                 # 检查 CDP 端点与 console page target
python -m agent cdp targets --json         # 只列 allin-console 的 page target
python -m agent cdp call --method listProjects --json
python -m agent cdp call --method logs --args-json '["allin", 60]' --json
```

安全边界：

- 只连 loopback（`127.0.0.1` / `localhost`），拒绝 `0.0.0.0` 与局域网地址；
- 只 attach `page` target，不碰 browser/service worker；
- 只读白名单：`listProjects` / `runningIds` / `logs` / `pluginState` / `panelData`；
- 写操作白名单：`start` / `stop` / `runCli` / `runPluginCommand`，必须同时给
  `--write --reason --effect --target-id`；`runCli` 只放行 `info/version/selfcheck/logs`，
  插件命令也必须显式声明 `plugin.command` effect；
- 调用经 `window.allin.*` 白名单与 IPC，不绕过 console 的 `contextIsolation` / `sandbox`。

示例：

```bash
python -m agent cdp call --method start --args-json '["allin"]' \
  --write --reason "release smoke 需要启停" --effect project.start --target-id <id>
```

启用方式由 allin-console 侧显式提供 `--remote-debugging-port`；本命令不会自行拉起或暴露浏览器端口。

## 任务编排器（原语）

`agent task` 只提供编排原语，不执行模型循环、不起服务、不重造 CI：

```bash
python -m agent task --help
python -m agent task list
python -m agent task status --id <task-id>
```

任务账本位于 `DATA_ROOT/.tasks/`，追加 JSONL 事件并用 sha256 串链。核心纪律：

- **租约 + fencing**：同一任务不能被两个活着的 owner 同时写；接管产生新 lease，旧 lease 迟到写入被拒。
- **outcome_unknown 阻断**：外部动作 `start` 后没有 `finish/fail` 的任务，恢复时只判 BLOCKED，绝不自动重放。
- **安全分类**：`mode: read-only|probe|check` 才允许 `reconcile --decision safe-retry`；`write` 必须人工裁决。

这是“总控入口 → 任务编排器”的可行性底座；真正的命令执行仍由 `capabilities.yml` 登记的四仓能力承担。

`hosts` 与 `doctor` 调子仓 CLI 做**现场核对**，不做缓存；`status` 看链条通不通（永远 exit 0）。

## 事实与简报

```bash
python -m agent facts                        # 三处事实源的联邦读（转发 allin，不搬运/不缓存）
python -m agent facts --strict               # 交叉校验有不一致即 exit 1
python -m agent brief                        # 一段式上下文：事实 + 知识 + 链条 + 契约（只读）
python -m agent brief --topic "轮换 吊销" --json   # --json：一份 payload 拿全四段
```

## 知识库

`kb` 是本仓的大脑：跨仓知识库索引自建自检，索引由四仓文档派生、不另存事实。

```bash
python -m agent kb build                     # 重建索引
python -m agent kb check                     # 源文档漂移（索引过期）即 exit 1
python -m agent kb stats                     # 条数与各仓分布
python -m agent kb --query "轮换 吊销" --budget 900   # 检索：命中带 id/摘要/路径，可回读原文再下结论
```

`brief` 的知识段只给指针：直接问 govrule 的 kb search，本仓不重排它的结果——
口径重排过一次，就会和 `govrule kb search` 说的不一样。

## 例行复验

```bash
python -m agent audit --record              # 用 trust/keys 核对 run/receipt 签名，结果入 log
python -m agent audit --freshness-days 7    # 最近一次成功 audit 超过 7 天 → exit 1（停摆）
python -m agent audit --ca-review-days 30   # CA 锚 30 天内到期提示；已过期 → exit 1
```

`audit` 看签名成不成立（失败 exit 1）；`--legacy` 兼容旧记录，`--limit N` 截取最近 N 条。
未签名的历史记录单列 `UNSIGNED`——不可验证不等于被篡改，但也不假装通过。

## 月账、掌权与全流程

```bash
python -m agent ledger status               # 本机月账差额（有未入账即 exit 1）
python -m agent ledger tick                 # 按日追加落账（幂等、只增不改；新建账本自动登记 INDEX）
python -m agent ledger push                 # 推送月账（含同笔 INDEX 登记）
python -m agent ledger install-automation   # 安装定时任务
python -m agent rollout show|advance|guard|reverse|validate   # 掌权比例状态机（判定/状态/锁全内嵌）
python -m agent flow --quick                # allin 全流程巡检（转发 auto_flow；绝不 push）
python -m agent guide build|check|run|versions    # 新人指南（docs/guide/）
```

`flow` 有 `--no-fetch`（离线）与 `--with-platform`（额外跑 platform 三件套）；绝不 push。
`guide run --scope cleanroom` 在干净环境复跑指南命令，`--full` 包含慢命令。

## 发版（三仓上 PyPI）与提交后提示

上 PyPI 的三个仓：`siwpan-agent`（本仓）/ `allin-governance` / `govrule`。

```bash
python ops/release_doctor.py     # 三仓发版体检：版本 vs PyPI / tag / 漏子包 / tag 后未发提交
```

**提交后钩子**（`.githooks/post-commit`）会在你改到包源码时顺口提一句，不改就不出声：

```
[release-hint] 本次提交改了包源码：agent/capabilities.py
  ! 本地 1.4.1 ≠ PyPI 1.4.0 —— 包源码改了但没发版
  → 发版体检：python ops/release_doctor.py（包名 siwpan-agent）
```

三个仓共用同一份检查器（`ops/release_hint.py` 只在本仓，另两仓回退到
`$AGENT_REPOS_ROOT/agent/ops/`）。安装是每克隆一次：

```bash
sh ops/setup_hooks.sh          # 装（core.hooksPath=.githooks）
sh ops/setup_hooks.sh --check  # 看状态
sh ops/setup_hooks.sh --remove # 取消
```

两条纪律（都是踩出来的）：

- **钩子是提醒，不是门禁**：`post-commit` 拿得到提交内容但不能 abort，
  且它要联网查 PyPI——「用钩子做必须联网的强校验，离线提交会被卡死」。
  任何异常都 exit 0。
- **噪声会杀死门禁**：只在本次提交触及 `packages` 声明目录或 `pyproject.toml`
  时才输出；改文档、改 ops 一律静默。「误报一次的门禁会被关掉」。

> 发版前记得重钉指纹：`python -m agent capabilities --refresh-fingerprints`。
> `governance` 组的指纹扫的是 allin-governance 的源码，**兄弟仓发版会改它**。

## 退出码约定

- **只读视图**（entry / status / facts / brief / kb stats / guide versions）不判失败，永远 exit 0；
- **判据类**（check / verify / wiring / audit / capabilities --check / hosts /
  facts --strict / kb check / ledger status）失败即 exit 1；
- `agent check` 内置 `agent-contract` 判据：**manifest.yml 版本必须等于打包版本**（pyproject 单源对齐）。

## 布局（参考 superengine）

只做四件事：**契约、桥接、装配、门禁**，不含任何算法。

```
agent/contracts/    契约版本（不跟随任何一仓发版）
agent/bridges/      唯一定读各仓契约的地方
agent/assembly.py   装配：三仓 + 契约 → 一张可校验的表（fail-loud）
agent/__main__.py   CLI 总线：17 个子命令，每个子命令一个同各模块
                    （check / brief / facts / capabilities / kb / hosts / wiring /
                     ledger / rollout / flow / audit / chain / guide / home …）
tools/gate          仓级门禁
tools/ci            CI 配置
tools/orchestration 编排路由（routes.yaml）
config/rollout.yml  rollout 状态机配置
preset/allin        allin 骨架预设
```

## 信任根

`trust/keys/` 放**公钥登记表**（一个指纹一个文件），验证方用它核对 run/receipt 签名：

```bash
govrule identity verify --record <file> --trust trust/keys
govrule receipt  verify --receipt <file> --trust trust/keys
```

签名者仓内的 `evidence/identity/public.json` 只用于自证；验证者应持有本目录的副本。
约定见 `trust/README.md`。

## 契约

- `manifest.yml`：本仓的身份、职责边界、消费的三个仓；
- 各被治理仓根下的 `agent.contract.yml`：声明角色、入口、拥有的面与禁止的面；
- `govrule` 的 `agent.entrypoint` 判据：核对契约不漂移。

消费者写契约、提供方实现能力、govrule 审批——沿用三仓已经验证的分工。

## 许可

MIT-0（MIT No Attribution）—— 与四仓中其他仓一致。详见 [LICENSE](LICENSE)。
