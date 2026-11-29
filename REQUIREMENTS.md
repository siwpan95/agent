# 需求清单（四仓没有的能力）

> 定位：agent 是**需求发起方**。这里只登记「现有四仓做不到」的事，
> 每条都先写清「已有能力是什么、试过哪条命令、缺口在哪、怎么算做完」。
> 不重复登记已经能做的事——那是文档，不是需求。
>
> 起始：2026-11-29 ｜ 状态：R1 / R2 / R4 已发版（2.5.12）；R10–R14 来自清洁室实测；R3 / R5 / R6 / R7 / R8 已发版（govrule 1.31.9）；R15 已发版（1.31.10）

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

## R3 govrule DSL 无法表达「整份文件豁免」 — ✅ govrule 1.31.9

| 项 | 内容 |
|---|---|
| 现象 | `facts/kb*.json` 是派生索引，里面抄了文档摘要中的历史盘符，g01 逐条判红（8 条） |
| 已有能力 | 参照 g01 有 `is_generated()`：文件头 2048 字符含 `do not edit` 即整份豁免；govrule 的 `exempt` 只支持匹配 `line` / `path` |
| 缺口 | **没有「取文件头」的抽取器**，所以 DSL 写不出「生成物整份跳过」 |
| 当前兜法 | agent 加 `.govrule.yml` 仓级政策排除 `facts/kb*.json`（能用，但是逐仓手写） |
| 验收 | **已达成（方案①）**：`generated()` 谓词 + `Item.generated`（头 2048 字符，标记集合与参照 `GENERATED_MARKERS` 逐字相同）；g01 把 `exempt generated` 放首位。agent 删掉 `.govrule.yml` 后 g01 仍 pass，并如实报 `exempted [generated=8]`。<br>方案②（`.gitattributes linguist-generated`）**未做**：本体系四个仓都没有该属性，加了也没人读；等真有仓用起来再加 |

## R4 生成物「新鲜度」没有判据 — ✅ 材料侧 2.5.12、kb 侧 agent 已实现

| 项 | 内容 |
|---|---|
| 现象 | `kb` / `materials` 有 `build`，没有 `--check`：产物过期或被人手改，没人发现；`facts` 系列已有 `build_* --check`，口径不统一。**踩到一个自证假绿**：`kb check` 若调写盘形态的 `build()`，会先覆盖再跟自己比 → 永远「一致」 |
| 已有能力 | `facts/build_licenses --check` 等 7 个 `--check` 子命令 |
| 缺口 | 派生类产物（kb / materials / 架构图）没有「重算并 diff」这道判据 |
| 业界做法 | 重新生成 + `git diff --exit-code`，有差异即失败（见文末借鉴记账） |
| 验收 | **已达成**：`agent kb check`、`materials build --check` 各一条；篡改产物即 `STALE + 变更 1：<id>` / exit 1。剩「进 CI」未做（见 R7） |

## R5 快照版本比较口径会让「发版」本身判红 — ✅ 已修（落后=gap / 倒挂=fail / 清单不符=fail）

| 项 | 内容 |
|---|---|
| 现象 | 公共核发 2.5.11 后，`agent wiring` 的 snapshot 边立刻 FAIL（2.5.10 vs 2.5.11），补 `init --force` 才转绿 |
| 已有能力 | `wiring` 已有三态 `ok / gap / fail` |
| 缺口 | 比较对象是「上游当前版本」，于是**红色只说明发了版，不说明漂移** |
| 验收 | **已达成**：落后 → `gap`（提示待升级）；倒挂（快照比上游新）→ `fail`；另加**完整性**：清单里每个文件的 sha256 对不上 → `fail`（手改/半拷/换行策略都在这层露出） |

## R6 `govrule` 从父目录调用会被命名空间包遮蔽 — ✅ govrule 1.31.9

| 项 | 内容 |
|---|---|
| 现象 | `cd /g/repos && ... -m govrule run` → `ImportError: cannot import name 'EXTRACTORS' from 'govrule.facts' (unknown location)` |
| 根因 | `python -m` 把 cwd 放进 `sys.path[0]`；仓根目录（无 `__init__.py`）成了命名空间包，而命名空间 `__path__` 是**所有同名目录的合集**，`govrule.facts` 先命中仓根里的 `facts/` 数据目录 |
| 已有能力 | 在仓内跑一切正常；agent 调它时 `cwd=govrule` 所以没暴露 |
| 缺口 | 无诊断、无提示；`ImportError` 指向一个「看起来存在」的模块 |
| 验收 | **已达成（选了「直接可用」而不是报错）**：`__main__` 检测遮蔽 → 收窄 `__path__` → 执行真包 `__init__`；回归测试就跑 `-m govrule --version`，cwd 取仓根父目录。<br>另：`agent check` 不再依赖「当前解释器里有 govrule」，改用 govrule 自己的 venv 且钉住 cwd |

## R7 agent 自身没有 CI / 没有发布判据 — ✅ 单仓部分已补

| 项 | 内容 |
|---|---|
| 现象 | 四仓里只有 agent 既无 `.github` 也无任何 tag；它的「门禁」目前靠人手跑 |
| 已有能力 | `govrule run --root ../agent`（本轮已 0 blocking）、`repocheck agent --self`、`agent wiring` |
| 缺口 | 没有「每次提交自动跑这三条」的编排；也没定义「谁审 agent」 |
| 验收 | `.github/workflows/ci.yml`：pytest（3.11 / 3.13）+ 能力目录分组探活，任一红即失败。**原验收里的三条跨仓判据在单仓 CI 跑不了**（要四仓并排），仍由 `agent check` 承担 —— 这是边界，不是遗漏 |

## R8 并发锁用例偶发失败 — ✅ 根因已修（测试自身，不是锁）

| 项 | 内容 |
|---|---|
| 现象 | `pytest` 全量首跑：`TestRolloutLock::test_serialized_updates` 失败；单跑 3 次 + 复跑全量均通过 |
| 已有能力 | 312 条单测；rollout 配置有 `--config` 校验 |
| 缺口 | **实测根因在测试**：worker 里写死本机绝对路径加进 sys.path，且父进程不看子进程退出码 —— 任何 worker 异常都被报成「并发 advance 丢更新」 |
| 验收 | **已达成**：root 从 `__file__` 推导；worker 回执写 traceback；父进程先验退出码再判档位。连跑 5 次全绿；另修 govrule CI（缺 `cryptography` 安装步骤，自建仓起一直红） |

## R10 `init --brownfield`：接入已有仓时冻结存量 — ✅ 2026-11-29 实测通过

| 项 | 内容 |
|---|---|
| 场景 | 新人拿自己的旧仓接入 allin。`init` 只适用于空仓：清洁室实测（`ni1o1/pygeo-tutorial`，Gitee MIT）接入后 **4/14 道红、17 条阻断**，其中 16 条是对方仓的存量 |
| 已有能力 | 每道门禁都有 `--write-baseline`，baseline 棘轮已实现；缺的是「一次跑齐」的入口 |
| 缺口 | `init` 无 brownfield 模式。存量被当成新债 ⇒ 新人第一天就面对一片红，只能学「忽略红」 |
| 验收 | **已达成（实测）**：旧仓（含 1 把存量假密钥）接入后 **13/14 clean；failed: g03-credentials**——g03 被 `_seed_baselines` 显式跳过（"密钥必须逐条人审，不冻结"）。新增一处未关文件后 **12/14**，g09 立刻红 ⇒ 老债不遮新债 |

## R11 项目登记：让外部仓被门禁看见 — ✅ governance 2.5.24

| 项 | 内容 |
|---|---|
| 场景 | 把第三方仓放在工作区 `repos/` 下，14 道门禁**完全看不见它**（清洁室 grep 命中 0） |
| 已有能力 | allin 有 `platform/registry/projects/*.yaml` + g17 完备性检查 |
| 缺口 | `init` 只生成 `tools/gate/governance/registry.json`（门禁清单），没有项目清单；也没有 `register` 子命令 |
| 验收 | **已达成**：`projects.py add ../x` 后 clean（1 个成员）；未登记的相邻仓给出「相邻仓未登记：../x（登记：projects.py add ../x）」。两道闸（父目录条目 > 64 / 相邻仓 > 8 → 静默）防止在 Temp 下扫出 32508 条红 |

## R12 remediation 去内部化 — ✅ governance 2.5.24

| 项 | 内容 |
|---|---|
| 场景 | 清洁室里 g03/g05 的 remediation 写 `~/.dsvault`、`facts/machine/<machine_id>`、`boundary` —— 新人读不懂 |
| 缺口 | 文案是给维护者看的，不是给使用者看的 |
| 验收 | **已达成（口径收敛）**：使用者可见的 remediation 文案全部可读可执行（g05 boundary 给 `git rm --cached` + `.gitignore`）；内部术语保留在**维护者视角的注释与常量**（`MACHINE_SKIP_DIRS` 必须用真实目录名）——「全文 grep 零命中」不可达也不该达 |

## R13 指南拆两册 + 版本不写死 — ✅ 2026-11-29（使用册 clean-room 自动化见 R19）

| 项 | 内容 |
|---|---|
| 场景 | 旧 `allin/docs/新人开发上手指南.md` 教的是「开发 allin」，不是「用这套东西管我的仓」；第 2 步写死 `2.5.1` |
| 已有能力 | 旧指南的 `verify` 代码块由 `tools/tutorial/verify_guide.py` 逐条执行（清洁室实测 6/7） |
| 缺口 | 「用」与「改」混在一页；版本号手写；命令不可执行；没有 HTML |
| 验收 | **已达成**：`agent/docs/guide/{index,use,dev}.html` 三页（源 `*.html.in`），使用册=三仓、开发册=四仓；版本由 `agent guide build` 从各仓 `pyproject`/`_version.py` 注入；`agent guide check` 进 CI；开发册 4 条命令由 `agent guide run --full` 逐条执行。<br>TTFHW：实测 init → 首次门禁 42 秒 → 纳入第二仓，全流程按读者视角跑通（期间撞到 `projects add` 兄弟目录崩溃，已发 2.5.20） |

## R14 接入演练常态化

| 项 | 内容 |
|---|---|
| 场景 | 一次性验证证明不了「换个人也能用」 |
| 缺口 | 没有定期用**陌生仓**做 clean-room 的机制 |
| 验收 | 脚本化：随机取一个 Gitee MIT 仓 → clone → 接入 → 记录结果；历史进 CI 工件 |

## R15 回执不符合任何交换格式 — ✅ govrule 1.31.10

| 项 | 内容 |
|---|---|
| 现象 | 回执是这条链上唯一「要给第三方看」的产物，却是自定结构（`subject: {package, version, artifacts}`）。别人要读得先读我们的文档，SLSA / in-toto 工具一个也用不上 |
| 已有能力 | `receipt record` 已经从字节算摘要、记验证输出、可签名——**内容是对的，外壳是私有的** |
| 缺口 | 缺标准外壳：`_type` / `subject[]`（每项 MUST 带 `digest`）/ `predicateType` |
| 验收 | **已达成**：回执 v3 = Statement v1，业务字段进 `predicate`；读侧五个助手同时认 v2/v3（既有回执不失忆）；签名随 `actor` 落到 `predicate`。顺带修掉两个既有 bug：`receipt.write` 下标取 receipt_id、`receipt list` 把时间戳记录当回执 |

---

## R16 `init` 之后首跑门禁会被「仓外命中」淹掉 — ✅ governance 2.5.21（方案 A）

| 项 | 内容 |
|---|---|
| 现象 | 在临时目录里 `init . --brownfield` 后首跑 `npm run check:governance`：**13/14 clean，g03 报 213 条阻断**——全部来自仓外（g03 的机器明文扫描会把工作区父目录浅扫一遍，`%TEMP%` 下的工具语料被当成密钥） |
| 已有能力 | `g03 --no-machine-plaintext` 可只判仓内；g03 源码注释里早记过这条（「实测 213 条」） |
| 缺口 | 默认开着整机扫描，而 `init` 的「下一步」提示没说要分辨仓内/仓外。新人第一次跑门禁就看到几百条红，TTFHW 直接崩 |
| 决策 | 2026-11-29 全哥选 **方案 A**：仓外命中降级 `warn`，整机卫生用 `allin-governance secrets-scan <目录>` 显式跑；`--no-machine-plaintext` 保留（连告警也不要） |
| 验收 | **已达成**：`blocking 0; warned N` + `note: machine-local plaintext: 仅告警…`；实测同样场景 14/14 clean、exit 0 |

## R19 使用册缺 clean-room 自动校验 — ✅ 2026-11-29（1.4 分钟）

| 项 | 内容 |
|---|---|
| 现象 | 开发册的命令跑在本机四仓上（`agent guide run --scope repo` 已实现）；使用册的命令要在一个**临时使用者仓**里跑，目前只做了人工实测（2026-11-29 亲手跑通 init / 首次门禁 / projects add） |
| 缺口 | `agent guide run --scope cleanroom` 还没实现：建临时仓 → `init . --brownfield` → 逐条跑使用册命令 → 断言输出 |
| 验收 | **已达成**：建临时使用者仓（含历史 + 一把示例密钥 + 独立 venv + 兄弟仓）→ 14 条命令全跑、**1.4 分钟**（含 pip 真装 + npm check）。整机扫描 `secrets-scan ~` 标 `data-slow`（实测 21 分钟，不属验收线）。支持 `data-rc="1"`：13/14 与 g03 BLOCK 是教学主线，故意红也算通过 |

## R20 指南在托管平台不能直接看 — ✅ 工作流已建（待 Pages 源设置）

| 项 | 内容 |
|---|---|
| 现象 | `docs/guide/*.html` 是给本地双击用的；Gitee/GitHub 的 blob 页只显示源码，分享链接给外部人等于发了一堆 HTML 源码 |
| 缺口 | 没有静态托管（Pages）。allin 有 deploy-pages，但那是 website，不是指南 |
| 验收 | **工作流已建**：`.github/workflows/pages.yml`（两 job：upload-pages-artifact@v4 只发 `docs/guide/` + deploy-pages@v4，权限最小化）。**剩余一步需在 GitHub 网页把 Pages source 设为 GitHub Actions**——仓库设置变更，不代做 |

## R21 `init --force` 会覆盖凭据豁免表 — ✅ governance 2.5.22 / 2.5.23

| 项 | 内容 |
|---|---|
| 现象 | 升级骨架（`init --force`）时 `credential-exemptions.tsv` 被模板覆盖，已填的路径豁免丢失。实测：对 aliyun 重铺骨架后，先前填的三条没了，g03 立刻又红 |
| 归因 | 该文件与 baseline 同性质（**本仓的账**），却按「出厂资产」处理（`force=force`） |
| 验收 | **已达成**：2.5.22 改 `force=False`（首次生成、之后不覆盖，与 baseline/allowlist 同等）；2.5.23 补 `--reset-exemptions`（唯一例外，且会在输出里说「旧条目不再生效」）。<br>测试带对照组：同一次 `--force` 里套装本体**确实**被覆盖，否则这条会因为「什么都没做」而通过 |

## R22 骨架升级没有 diff 预览 — ✅ governance 2.5.22

| 项 | 内容 |
|---|---|
| 现象 | 使用者装了新版内核后，旧仓里的门禁脚本仍是旧版。唯一升级路径是 `init --force`，而它一次性覆盖 40+ 文件，**看不到将要改什么** |
| 已有能力 | `init --dry-run` 只给「新建/保留/覆盖」的计数与文件名，不给内容差异 |
| 缺口 | 升级是常态（本轮 2.5.20 → 2.5.21 就改了 gate 行为），却没有「先看 diff 再落」的路径 |
| 验收 | **已达成**：`--diff` 给逐文件 unified diff，覆盖项带 `(+n/-m)` 摘要（同一份 diff 算出，不另算一遍）。<br>「`--force` 前要求显式确认」**未做**：`--force` 本身就是显式动作，再叠一层交互确认在非交互环境会挂；改为把「覆盖了哪些、差多少行、差在哪」全部打印出来 |

## 借鉴记账

| 来源 | 许可 | 借用范围 |
|---|---|---|
| [Agent Wranglers · Keep generated code apart](https://agentwranglers.se/playbook/architecture/structure/generated-code-apart) | CC BY 4.0（要求署名并附链接） | R4 的「重新生成 + `git diff --exit-code`」判据；Go 的 `// Code generated ... DO NOT EDIT` 标记约定 |
| [GitHub Linguist 属性](https://github.com/github-linguist/linguist) | MIT | R3 备选方案：`.gitattributes` 的 `linguist-generated` 可机器读，免扫文件内容 |
