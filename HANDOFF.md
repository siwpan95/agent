# 四仓交接（2026-11-29）

> **状态横幅（2026-12-01 补）**：本文「暂停一切开发与修复」的前提**已失效**——四仓已恢复推进，
> 下表版本/提交均为 2026-11-29 的时点值。要现值用 `agent facts` / `agent brief` 现取，
> **不要把本文当现值引用**（本节按「时点快照必须带状态横幅」的约定加上）。

> **状态：暂停一切开发与修复。** 本文只做交接准备，不含任何待执行的改动。
> 交接对象：下一台机器 / 下一次会话的 agent。
> 设计与依据在各仓文档里；本文只回答「现在是什么状态、按什么顺序恢复」。

## 一、四仓状态（冻结快照）

| 仓 | 分支 | 本地 | Gitee | GitHub | 工作树 | 版本 |
|---|---|---|---|---|---|---|
| `agent` | master | `caa5cf3` | `caa5cf3` | 无远端 | 干净 | — |
| `allin` | master | `602adae` | `602adae` | `602adae` | 干净 | 消费 governance `2.5.10` |
| `allin-governance` | master | `77a821d` | `77a821d` | `77a821d` | 干净 | `2.5.10` |
| `govrule` | main | `01a5781` | `01a5781` | 无远端 | 干净 | `1.31.1` |

四仓本地与远端 SHA 逐字符一致（`git ls-remote` 复核）。

## 二、角色（用户定调）

```
agent + 知识库 = 大脑（需求发起、装配、调度）
governance = 公共核 / 能力层（体检、门禁规则、月账草稿）
allin = 事实源 + 文档枢纽（各机分区、月账、registry、观测态）
govrule = 总线桥接 / 判据解释 / 审批交付 / 时间戳
```

推进顺序：`agent 带动需求 → allin 需求带动生产 → governance 生产带动 govrule 更新`。
禁止反过来靠修补驱动。

### 2.1 治理大脑已物理迁入本仓（2026-11-30）

「agent + 知识库 = 大脑」从定调落成物理事实：大脑四件套已从 `allin` 迁来
（全哥定调「大脑必须丢进 agent 总入口」；allin 的 `agent.contract.yml` 本来就把
「会话总控」列为 forbids，大脑放 allin 一直是历史违例）：

| 迁入物 | 落点 | 作用 |
|---|---|---|
| DSH 部署包 + GOVERNANCE 手改真身 + 渲染器 | `preset/allin/` | 治理人格唯一手改源；`refresh-gov-block.py` 渲染四形态副本 |
| WorkBuddy 形态 | `.workbuddy/skills/allin-governance-agent/` | 人格的 WorkBuddy 投影（渲染产物） |
| 路由台账 | `tools/orchestration/routes.yaml` | 17 个专项 skill 的机器可读唯一事实源 |
| 对账门禁 g21 | `tools/gate/agent_parity.py` | 台账 ⇄ 双形态锚点 ⇄ 两仓真身目录 ⇄ SPEC-204 声明数 |

**跨仓形态（迁移后的既定事实，不是缺陷）**：
- 专项技能**真身仍在 allin**（`.workbuddy/skills/` 17 个目录）——控制面编排执行知识。
- 架构叙事 `SPEC-204` 仍在 allin——被治理仓的制度。
- 故 `agent_parity.py` 双仓读取：`ALLIN_ROOT = ROOT.parent / "allin"`，`skill_dirs()` 取两仓并集，
  `resolve_entry()` 两仓探测。**跑它对仓要求：allin 与本仓同发布区。**
- `agent_parity.py` 的 `DECLARED_SITES` 跨仓读 `allin:docs/规范/SPEC-204-系统架构.md`。
- 常驻回归：`tests/test_brain_parity.py`（parity + 渲染同步；allin 缺失时显式 skip，不假装绿）。

**本仓语义提醒**：人格文本里的「本仓」指它治理的 allin 工作区，不是 agent 仓——
文件位置换了，治理对象不变。

## 三、接线（`agent wiring`，9 条边）

| 从 | 到 | 类型 | 断言 | 当前 |
|---|---|---|---|---|
| agent | govrule | call | `identity --help` | ok |
| agent | govrule | call | `kb --help` | ok |
| agent | allin-governance | call | `venv --help` | ok |
| agent | allin | read | docs 存在 | ok |
| allin | allin-governance | import | `docs_contract.read_text` | ok |
| allin | allin-governance | import | `_repocheck.scanctx.ProjectContext` | ok |
| govrule | allin | config | `.govrule.yml` 有 `exclude` | ok |
| govrule | agent | config | GitHub 远端 | **gap**（无远端，workflow 不触发） |
| govrule | allin-governance | snapshot | 版本一致 | **FAIL**（2.5.9 vs 2.5.10） |

最后实测：`9 边：7 ok / 1 gap / 1 fail`。
两条 doc 边（README/指南长期存在）已删除——存在性永真，是噪音。

## 四、已完成（按仓）

**agent**
- `wiring`（分层断言 + Mermaid + `--json`）、`brief`、`kb`、`audit`、`status`；
- `agent.contract.yml`：总入口只装配、不解释判据；
- `tests/test_wiring.py`；本文件为交接权威入口。

**allin**
- `docs_index.py` 回退补 governance 源码路径（裸 clone 曾 `ModuleNotFoundError`）；
- 本机月账草稿：`docs/记录/月账草稿/2026-11-29-月账草稿-DESKTOP-8RSV60V.md`，登记 `REC-ML-01`；
- `docs_index` blocking=0，提交时全量门禁通过（无 `--no-verify`）。

**allin-governance**
- `ledger draft`：单机月账草稿；**多源直接拒绝**（铁律 6，不跨机合并）；
- `2.5.10` 修包形态缺件：`_facts/sha256util.py` 随包分发、`sys.path` 补 `cwd/tools`；
- `materials`（docs → id/digest/status）原本就有——agent 知识库应复用，不要另造。

**govrule**
- 对象链 order→run→flow→receipt；签名 + RFC3161；`identity rotate` 双签 + 链校验；
- `audit` / `timestamp` / `consume-verify`；治理快照已同步到 `2.5.9`；
- `monthly` 是原型，**不再扩展**；跨机合并已在 `1.31.1` 撤回。
  **2026-11-30 已清理**：`govrule/ledger.py` 与 `monthly` CLI 一并删除；月账草稿统一走
  `allin-governance ledger draft`，落账走 `agent ledger tick`。
- `rollout` 状态机 2026-11-30 **全内嵌**到本仓：判定（档位/分桶/熔断/方向）+ 状态真身
  `config/rollout.yml` + 锁 + CLI + 夜间编排都在 `agent/rollout.py` 与 `tools/ci/nightly.py`。
  曾短暂让本仓 subprocess 调 `govrule rollout-plan`，但那份状态机已停止演进，
  作为依赖会锁死后续开发——故整体内嵌，govrule 侧实现与 CI step 同步删除，零跨仓依赖。

## 五、未结事项（按优先级，暂停期间不动）

1. **快照落后一版**：`govrule/tools/gate/governance/GENERATED.json` = 2.5.9，上游 governance = 2.5.10。
   `agent wiring` 判 FAIL。恢复后用 `allin-governance init --force <govrule>` 升级并重跑门禁。
2. **govrule 无 GitHub 远端**：`release-verify.yml` 静态存在但不会触发（wiring 记 gap）。
3. **月账 21 天未入账**：本机日报 28 天，现有月账只记 7 天。草稿已生成，**事实源未补录**，需人审。
4. **另两台机器日报不在本机**：各机自跑 `ledger draft`；**严禁合并三机月账**（铁律 6）。
5. **TextCNN 未接大脑**：governance `ml` 的语料与路由尚未接入 `agent kb/brief`。
6. **知识库重复**：agent 的 `kb` 与 governance `materials` 功能重叠，应收敛到后者。

## 六、恢复入口（只读验证）

```bash
cd /g/repos/agent            && python -m agent wiring
cd /g/repos/govrule          && .venv/Scripts/python.exe -m govrule run --rules rules --root . --quiet
cd /g/repos/allin            && .venv/Scripts/python.exe tools/gate/docs_index.py
cd /g/repos/allin-governance && PYTHONPATH=src python -m allin_governance --help
```

## 七、交接纪律

- 不跨机合并月账（铁律 6：各机只写自己那份）；
- agent 不解释判据，只装配与调度；
- 不用 `--no-verify` 绕过门禁；
- 恢复推进时严格按 `agent 需求 → allin 生产 → governance 能力 → govrule 消费` 顺序；
- 本文件由 agent 仓持有（契约 `owns: 交接`）；变更只改这一处。

## 需他机同步（2026-12-10，tnt 扎根 token 收口）

| 仓 | 同步动作 | 校验 |
|---|---|---|
| **tnt-lang** | `git pull`；`pip install -e .`（0.22.0 含 machinebind） | `python -m tntlang machine id` 打印本机 MID |
| **SOP** | `git pull`；`export TNT_LANG_HOME=<tnt-lang>` | `tools/tnt_machine_cipher.py id` 能打印 MID |
| **allin-governance** | `git pull`；`pip install -e . --no-build-isolation` | `g15 blocking=0`（契约已改：md 是 历史 的别名） |
| **allin** | `git pull`；跑 `tools/gate/make_doc_aliases.ps1` | `docs/历史` 为真身、`docs/md` 为 junction |
| **agent** | `git pull` | `tnt-registry.yml` 112 条（含 2 条月账封存） |

注意：
- 各机只封存自己那份月账（铁律 6），跨机合并需人工裁决；密文可上传，明文明年起不入库。
- 专家包已改名 **tnt-allin 平台管理者**：默认全权限，但调用需显式授权，grant/deny 入账本。
- 若他机 `core.symlinks=false`，别名 junction 由 `make_doc_aliases.ps1` 重建，不要提交别名目录。
