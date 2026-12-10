# 月账与凭据的机器绑定（本包必守流程）

> 上级依据：`allin/architecture/adr/ADR-0012-机器归属与月账取证.md`（取证与归属）、
> `allin/architecture/adr/ADR-010` 家族中的机器绑定口径（`tnt-lang` 仓 `docs/ADR-010-机器唯一码绑定.md`）。
> 本文件只讲**本包怎么执行**，不重述原理。

## 一、何时用哪条通道

| 场景 | 通道 | 命令 |
|---|---|---|
| 月账入库（仓内留档） | 只提交密文 `.tntm` | `python scripts/machine_flow.py --file <月账.md>` |
| 本机凭据 | 机器绑定，明文不出本机 | `python -m tntlang machine seal <file> --ledger evidence/tnt-flow.jsonl` |
| 需跨机交换的产物 | **不要**用机器绑定 | 走 `sop_crypto`（口令/密钥文件） |

判断口诀：**要给别人解 → 口令；只在本机看 → 机器绑定。**

## 二、月账入库三步（自 2026-12 起强制）

1. **本机封存**
   ```bash
   cd <tnt-lang>
   python scripts/machine_flow.py --file <月账路径> --ledger <仓>/evidence/tnt-flow.jsonl
   ```
   脚本会依次验证：封存 → 解封逐字节一致 → 篡改拒绝（exit 1）→ 换机拒绝（exit 2）。
   任一不通过即中止，**不允许"先提交再说"**。

2. **只提交密文**
   `.gitignore` 已排除 `docs/事实源/机器/*/月账/*.md`，只放行 `*.md.tntm`。
   `git status` 里出现明文月账即视为违规（g05/g13 会抓）。

3. **登记审计面**
   在 `agent/tnt-registry.yml` 追加一条：`id / digest(密文) / size / kind=datum /
   domain=docs / source / mid_commit / sealed / status=active`。
   **禁止写入明文 MID**（`MID-` 前缀出现即视为泄露）。

## 三、失败语义（照抄，不许改）

| 现象 | 含义 | 处置 |
|---|---|---|
| `exit 1` InvalidTag | 密文被改 / 路径被改 / 大小被改 | 从原文件重封，不要修补密文 |
| `exit 2` 机器码承诺不符 | 非本机（换机或硬件换件） | 旧机在场 `rebind`；否则该容器不可恢复 |
| 脚本任一步 FAIL | 封存链不成立 | 停止入库，先查硬件字段是否缺失（主板序列号常为空） |

## 四、边界（写给未来的自己）

- 机器绑定**不是** TPM：管理员级可读内存；它只保证"换机不可读、换机不可改"。
- 已入库的 2026-11 / 2026-12 明文**不删**：它们是 ADR-0012 的取证底物，且已在 git 历史中，
  删除 HEAD 不减暴露。新月份按上表执行即可。
- 换盘/换网卡会让旧容器解不开，这是设计目标；**备份 .tntm 时同时备份当时的机器快照信息**
  （型号+序列号清单，不含 MID），否则换件后无法判断是哪台机器封的。
