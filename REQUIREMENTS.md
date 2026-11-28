# 需求清单（四仓没有的能力）

> 定位：agent 是**需求发起方**。这里只登记「现有四仓做不到」的事，
> 每条都先写清「已有能力是什么、试过哪条命令、缺口在哪、怎么算做完」。
> 不重复登记已经能做的事——那是文档，不是需求。
>
> 起始：2026-11-29 ｜ 状态：R1 / R2 / R4 **已实现并发版（allin-governance 2.5.12）**；R3 / R5 / R6 / R7 / R8 未做

## 判定方法（先看已有，再记需求）

```
govrule  run --root <仓>                  # 判据（21 道门禁的 DSL 表达）
allin-governance repocheck <仓> --self     # 仓体卫生（30 条规则 + 健康分）
allin-governance scan|deps|secrets-scan    # 扫盘 / 依赖对账 / 凭据扫描
allin-governance facts|materials|ledger    # 机器事实 / 物料主数据 / 月账
agent wiring|verify|brief|kb|audit         # 接线 / 契约 / 上下文 / 知识库 / 验签
```

**本轮实测结论**：agent 仓在 `govrule` 下首判 **blocking 9**（1 契约 + 8 盘符），
在 `repocheck --self` 下 **1 error**（2 个 `.pem`）+ 2 条子目录误判。
9 条里 **8 条是生成物标记位置错**（已修，未新增判据）、**1 条是判据按角色判错**（已修）。
剩下的是下面这些真缺口。

---

## R1 `.pem` 应按内容判「私钥」，不按后缀一刀切 — ✅ 2.5.12 已实现

| 项 | 内容 |
|---|---|
| 现象 | `repocheck agent --self` 报 error：`2 个敏感文件入库：trust/ca/digicert-root-g4.pem, digicert-tsa-chain-2026-11.pem` |
| 已有能力 | `_repocheck/rules_vcs.py` 规则 22 已有**内容门**先例：`.npmrc` / `.pypirc` 只有出现 `_authToken/_password` 才算敏感 |
| 缺口 | `.pem` / `.key` 走 `_SENSITIVE_SUFFIXES` 后缀一刀切；**公共 CA 根证书不是秘密**（它本来就该公开分发） |
| 原型验证 | 把 `.pem` 并入内容门（含 `PRIVATE KEY` 才算敏感）后：agent error 消失，健康分 **9.5 → 9.6**，真实私钥仍会被抓 |
| 验收 | ① 私钥入库 → error；② DigiCert 根证书入库 → 无 error；③ 两条写成测试。**已达成**：`_toolkit/test_repocheck_shape.py` 3 条；agent error 消失、健康分 9.5→9.6 |

## R2 `repocheck` 认不出「单仓」形态 — ✅ 2.5.12 已实现

| 项 | 内容 |
|---|---|
| 现象 | `repocheck agent --self` 报「发现项目数 3」，把 `agent/agent`、`agent/tests` 当独立项目，判「无 .git / 无 README」 |
| 已有能力 | `--profile monorepo/component` + `--exclude` 可以绕开（allin 自己就这么用） |
| 缺口 | 判据依赖操作者背住 profile/exclude 咒语；**用错了不报「用法错」，而是报一堆像真问题的 error** |
| 验收 | 根有 `.git` 时默认只判根，子目录不再当项目。**已达成**：agent 项目数 3→1、健康分 7.2→9.6；allin（monorepo profile）仍 3 个、发布区仍 78 个 |

## R3 govrule DSL 无法表达「整份文件豁免」

| 项 | 内容 |
|---|---|
| 现象 | `facts/kb*.json` 是派生索引，里面抄了文档摘要中的历史盘符，g01 逐条判红（8 条） |
| 已有能力 | 参照 g01 有 `is_generated()`：文件头 2048 字符含 `do not edit` 即整份豁免；govrule 的 `exempt` 只支持匹配 `line` / `path` |
| 缺口 | **没有「取文件头」的抽取器**，所以 DSL 写不出「生成物整份跳过」 |
| 当前兜法 | agent 加 `.govrule.yml` 仓级政策排除 `facts/kb*.json`（能用，但是逐仓手写） |
| 验收 | 二选一：① 新增 extractor `file-head(n)` 或 `generated()` 断言；② 直接读 `.gitattributes` 的 `linguist-generated`（见 R4 依据） |

## R4 生成物「新鲜度」没有判据 — ✅ 材料侧 2.5.12、kb 侧 agent 已实现

| 项 | 内容 |
|---|---|
| 现象 | `kb` / `materials` 有 `build`，没有 `--check`：产物过期或被人手改，没人发现；`facts` 系列已有 `build_* --check`，口径不统一。**踩到一个自证假绿**：`kb check` 若调写盘形态的 `build()`，会先覆盖再跟自己比 → 永远「一致」 |
| 已有能力 | `facts/build_licenses --check` 等 7 个 `--check` 子命令 |
| 缺口 | 派生类产物（kb / materials / 架构图）没有「重算并 diff」这道判据 |
| 业界做法 | 重新生成 + `git diff --exit-code`，有差异即失败（见文末借鉴记账） |
| 验收 | **已达成**：`agent kb check`、`materials build --check` 各一条；篡改产物即 `STALE + 变更 1：<id>` / exit 1。剩「进 CI」未做（见 R7） |

## R5 快照版本比较口径会让「发版」本身判红

| 项 | 内容 |
|---|---|
| 现象 | 公共核发 2.5.11 后，`agent wiring` 的 snapshot 边立刻 FAIL（2.5.10 vs 2.5.11），补 `init --force` 才转绿 |
| 已有能力 | `wiring` 已有三态 `ok / gap / fail` |
| 缺口 | 比较对象是「上游当前版本」，于是**红色只说明发了版，不说明漂移** |
| 验收 | 比较「本仓声明的快照版本」：落后 → `gap`（提示待升级）；倒挂（快照比上游新）→ `fail` |

## R6 `govrule` 从父目录调用会被命名空间包遮蔽

| 项 | 内容 |
|---|---|
| 现象 | `cd /g/repos && ... -m govrule run` → `ImportError: cannot import name 'EXTRACTORS' from 'govrule.facts' (unknown location)` |
| 根因 | `python -m` 把 cwd 放进 `sys.path[0]`，`/g/repos/govrule/` 目录（无 `__init__.py`）被当成命名空间包，遮住真包 |
| 已有能力 | 在仓内跑一切正常；agent 调它时 `cwd=govrule` 所以没暴露 |
| 缺口 | 无诊断、无提示；只有 `ImportError` 指向一个「看起来存在」的模块 |
| 验收 | 从任意 cwd 调用给出可读错误（「请 cd 到 govrule 仓根」）或直接可用；加一条测试 |

## R7 agent 自身没有 CI / 没有发布判据

| 项 | 内容 |
|---|---|
| 现象 | 四仓里只有 agent 既无 `.github` 也无任何 tag；它的「门禁」目前靠人手跑 |
| 已有能力 | `govrule run --root ../agent`（本轮已 0 blocking）、`repocheck agent --self`、`agent wiring` |
| 缺口 | 没有「每次提交自动跑这三条」的编排；也没定义「谁审 agent」 |
| 验收 | CI 里三条命令；任一红即失败；`agent verify` 作为契约闸门 |

## R8 并发锁用例偶发失败

| 项 | 内容 |
|---|---|
| 现象 | `pytest` 全量首跑：`TestRolloutLock::test_serialized_updates` 失败；单跑 3 次 + 复跑全量均通过 |
| 已有能力 | 312 条单测；rollout 配置有 `--config` 校验 |
| 缺口 | 该用例依赖时序/文件锁，无重试与隔离；偶发失败会训练人「忽略红」 |
| 验收 | 连续 20 次全量跑零失败；或标记 `flaky` 并单列，不计入绿灯 |

---

## 借鉴记账

| 来源 | 许可 | 借用范围 |
|---|---|---|
| [Agent Wranglers · Keep generated code apart](https://agentwranglers.se/playbook/architecture/structure/generated-code-apart) | CC BY 4.0（要求署名并附链接） | R4 的「重新生成 + `git diff --exit-code`」判据；Go 的 `// Code generated ... DO NOT EDIT` 标记约定 |
| [GitHub Linguist 属性](https://github.com/github-linguist/linguist) | MIT | R3 备选方案：`.gitattributes` 的 `linguist-generated` 可机器读，免扫文件内容 |
