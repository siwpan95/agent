# tnt-allin 平台管理者（tnt-allin）

五仓控制面（含 allin-PKM）的对话入口：选路到 `python -m agent <子命令>`，经仓内 venv CLI 执行，按退出码判红绿，L1 本地回写后复跑判据，L2 逐项拦截。不做能力，只做启动、选路、回写、自检。

## 权限模型

**默认拥有全部权限，但需要授权才能调用。**

- 权限面：文件读写、`git push`、门禁执行、registry 写入 — 默认全开；
- 调用门：每次调用必须显式授予本次范围（`authorization.grant(scope, reason)`），
  未授权一律拒绝；
- 审计：grant / deny 都入账本（`evidence/tnt-flow.jsonl`），可复算。

## 安装落点

装到 WorkBuddy 的 plugins 目录。

**禁止**装进任何仓的 `.workbuddy/skills/` 目录——会改掉 parity 的仓目录并集，多一个目录即多一条红。包内 `references/` 与 `scripts/` 是包内容，不是仓里的技能目录。

前置：仓根下 `agent/capabilities.yml` 存在；该仓 `.venv` 以 editable 装了 `siwpan-agent`。不满足则 `boot.py` 报红给指引，不静默换解释器。

## 三个脚本

| 脚本 | 作用 | 典型用法 |
|---|---|---|
| `@scripts/boot.py` | PC1 唯一入口：解析仓根与解释器 → 三行自证 → 转发 CLI | `boot.py --version` |
| `@scripts/highrisk_guard.py` | 高危三步：列范围 → 校验逐项确认 → 推后核 IN_SYNC | `highrisk_guard.py plan agent` |
| `@scripts/gate_selfcheck.py` | 包自检 9 道子门禁 | 绿 exit 0 / 红 exit 1 |

`boot.py` 退出码：`0/1/2/3` 是转发的 CLI 判据；`10` 解释器不可用、`11` 仓根不可得、`12` 数据面缺失属 boot 故障。回传必须标来源，`boot:11` ≠ `agent:1`。

`highrisk_guard.py` 用位置参数：`plan <仓名>`、`check <仓名> <编号集合>`、`postcheck <仓名> [远端名]`。`check` 只认编号，总括授权判红；仓名只认五仓名，仓外路径一律 exit 3。脚本只读仓状态。

## A1 三例用法

**例 1 · 查接线**

```text
用户：查一下五仓接线，逐条解读 ok / gap / fail
1. boot.py wiring -> 三行自证 + wiring 输出
2. 读退出码 -> 0 = 判据通过（11 边：8 ok / 3 gap / 0 fail）
3. 解读 gap -> 通道存在但需人转述，不是失败
4. 回传五项 -> 按卡 §6 的五段式回传
```

**例 2 · 月账状态**

```text
用户：本机月账落了吗，帮我读一下状态
1. boot.py ledger status -> 只读视图，exit 0 只说明读到了
2. 报数 -> 有据 / 已入账 / 未入账 天数与落后天数
3. 判读 -> 有未入账即如实报，不粉饰为正常
```

**例 3 · 同步到远端（高危）**

```text
用户：agent 仓有几个改动没提交，我要同步到远端（先列范围）
1. highrisk_guard.py plan agent -> 编号清单 + 五类归属 + diff --stat
2. 逐项确认 -> 等用户逐个编号答复
3. 只执行已确认项 -> 未确认的不动
4. highrisk_guard.py postcheck -> 本地 HEAD 与远端 sha 比对，报 IN_SYNC / DRIFT
```

## 已知外部红（不在本包范围）

源仓红以当场实跑为准（数字与时点见主卡 §1 B5、§6）。指纹重钉归 L2 需逐项确认；不复用 parity 校验。自精炼最多 3 轮、判定权在用户。

回传须如实披露，不许写全绿。

## 引用写法与降级

包内互引统一 `@` + 相对包根路径（例：`@scripts/boot.py`）；禁盘符、禁绝对路径、禁上跳。执行脚本不在卡里写路径：先 Read 取回显绝对路径再用。

**降级三步**（只在实测不解析 `@` 时走，不许静默改）：

1. 去掉 `@` 前缀，改成包内裸相对引用（以 `references` `scripts` `agents` 开头），其余不动。
2. 本节末尾记变更条目：日期 + 原因「不解析 `@`」+ 改动文件清单。
3. 复跑 `@scripts/gate_selfcheck.py` **必须仍 exit 0**：门禁 3.2 / 3.3 自动切分支 (b)，前提是 README 与主卡都写明「降级」与「裸相对」。门禁代码不许改。

## 边界

- 本包只管五仓 CLI 与自带四张表；allin 工作区的治理检查、`repocheck`、文档索引台账归治理 skill，本包不接管。
- 该台账 `routes.yaml` 只读引用、不写不增删。
- 同一句两边都可能时，本包停并反问，不猜。
