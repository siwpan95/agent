# 四仓交接（2026-11-29）

> 交接对象：下一台机器 / 下一次会话的 agent。
> 本文只记「做完了什么、卡在哪、下一步按什么顺序」，不重复设计与依据（那些在各仓文档里）。

## 一、角色与接线

| 仓 | 角色 | 入口 | 现状 |
|---|---|---|---|
| `agent` | 总入口：需求发起、装配、知识库（大脑） | `python -m agent wiring` / `brief` / `kb` / `status` / `audit` | 已有 `wiring` 自检，四仓契约齐 |
| `allin` | 各机事实源（分区/月账/registry/观测态）+ 文档枢纽 | `docs/新人开发上手指南.md`；`npm run check` | 文档门禁可跑（修了 `docs_contract` 导入） |
| `allin-governance` | 公共核：能力层（体检/扫描/门禁规则/月账草稿） | `python -m allin_governance --help` | 新增 `ledger draft`（单机） |
| `govrule` | 桥接层：判据 DSL/审批/交付/时间戳 | `python -m govrule run ...` | 1.31.1，已撤回跨机合并 |

接线（`agent wiring` 实测 pass，10 条边 / 5 类）：

| 从 | 到 | 类型 | 用途 |
|---|---|---|---|
| agent | govrule | call | 审计：`identity`/`receipt` 子命令 |
| agent | govrule | call | 知识库：`kb` 子命令 |
| agent | allin-governance | call | `venv check` |
| agent | allin | read | 知识库遍历 allin docs |
| allin | allin-governance | import | `docs_contract`（文档判据） |
| allin | allin-governance | import | `_repocheck`（仓体体检） |
| allin | govrule | doc | 指南指向 govrule 的设计决策/规则/对齐文档 |
| govrule | allin | config | 读 `.govrule.yml` 仓级政策 |
| govrule | allin-governance | doc | 需求→审批交付分工（仅 CHANGELOG 记录） |
| govrule | agent | config | 发布后验证 checkout 信任根（pin） |

`agent wiring` 额外输出 Mermaid 图；`--json` 给机器读。

## 二、接线自检（2026-11-29 升级）

`agent wiring` 现在分层断言：L0 存在 / L1 import+符号、CLI+子命令 / L2 config 必需键 / version 比快照版本。
三态：`ok` / `gap`（运行条件不具备，不算通过）/ `fail`。

实测 9 条边：8 ok / 1 gap / 0 fail。新增一条**此前完全没声明**的边：

| 边 | 发现 |
|---|---|
| govrule → allin-governance（snapshot） | 快照 2.5.0，上游已 2.5.9；已用 `init --force` 升级并转绿 |

gap 一条：`govrule → agent` 的发布后验证 workflow 需要 GitHub 远端，govrule 只有 Gitee ⇒ 静态存在、运行不可达。

## 三、已完成（按仓）

**agent**
- `kb`：跨四仓索引（govrule INDEX + 其余遍历），`search/list/stats`；
- `brief`：知识指针 + 链条状态 + 四仓契约；
- `audit`：签名/停摆/CA 复审/legacy 钥；
- `wiring`：接线静态自检（本文件发布时 pass）。

**govrule**
- 对象链：order → run → flow → receipt；签名 + RFC3161；`identity rotate` 双签 + 链校验；
- `audit`（identity/receipt）+ `timestamp` + `consume-verify`；
- `kb`（单仓索引）；`monthly` 原型（**已降级，不再扩展**）。

**allin-governance**
- `ledger draft`：从 WorkBuddy 日报聚合单机月账草稿；多源直接拒绝（铁律 6）；
- 复核 `materials`（docs → id/digest/status）已存在——**知识库数据源应复用它，而非另造**。

**allin**
- `tools/gate/docs_index.py` 回退补 `allin-governance` 源码路径（裸 clone 曾直接 ModuleNotFoundError）；
- 月账草稿（本机 `DESKTOP-8RSV60V`）已生成并登记 `REC-ML-01`，`docs_index` blocking=0；
- **未提交**：`pre-commit` 全量门禁仍失败（见下）。

## 四、卡点（按优先级）

1. ~~allin 提交被 pre-commit 拦住~~ **已解决（2026-11-29）**：根因是 governance 包缺 `_facts/sha256util.py`
   与包内形态推不出 `tools/`；修在 governance 2.5.10，allin 已提交并三端同步（`602adae`）。
   原失败项（保留作记录）：
   - `allin_governance._facts.build_licenses --check`
   - `pytest tests/test_allin_cli.py tests/test_gate_strict_skip.py tests/test_auto_flow.py`
   - `pytest tests/test_p2_sec_remediation.py tests/test_p2_convergence.py`
   - `pytest tests/test_docs_contract_pure.py tests/test_repo_hygiene_pure.py tests/test_facts_cli_pure.py tests/test_gitee_release_pure.py`
   需逐项看输出，**不要用 `--no-verify` 绕过**。
2. **govrule 无 GitHub 远端**（只有 Gitee）。`release-verify.yml` 假设 GitHub 镜像存在，实际不会触发。
3. **三机日报不在一处**：本机只能扫 `C:/Users/psw/WorkBuddy`；另两台的月账要各机自跑 `ledger draft`。
4. **`TextCNN`（governance `ml`）未接大脑**：语料与路由尚未接入 `agent kb/brief`。

## 五、下一步顺序（按用户定的链路）

1. **agent 发起需求**（agent→allin/govrule）：把「月账补齐」「判据解释权」写成需求条目，落到 allin 记录；
2. **allin 生产**（allin→governance/govrule）：allin 定判据与格式，governance 实现能力、govrule 出判据 DSL；
3. **governance 更新**（governance→govrule）：公共核升版后，govrule 按版本消费，不复制实现。

## 六、明确不做

- 不跨机合并月账（铁律 6）；
- 不让 agent 解释判据（只装配与调度）；
- 不在 allin 未过门禁时强推（不用 `--no-verify`）。
