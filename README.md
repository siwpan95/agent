# agent —— 总控 / 总入口

> **定位**：agent 是这套体系的**控制面与唯一入口**。它不持有各机事实，不写被治理仓的数据，
> 也不替代 govrule 做判据；它负责**选路、编排、把需求分派给能力层、把产物交给判据层**。
>
> 这个仓独立存在，是因为 agent 逻辑此前散落在被治理仓的角落（gate 脚本、审计日志、
> 上下文文件），导致「谁在总控」随会话摇摆，事实源也被控制逻辑污染。
> **总控必须有一个唯一、可版本化、可被别仓引用的家**。

## 四仓分工

| 仓 | 职责 | 不做什么 |
|---|---|---|
| `agent` | 总控、总入口、选路、会话编排 | 不持有机器事实、不写 registry |
| `allin` | 面向**各机事实源**：分区、月账、机器事实、项目登记 | 不做通用扫描能力、不自定义判据 |
| `allin-governance` | 面向 **allin** 的能力层：`scan --catalog`、`facts`、20 道门禁 | 不替消费仓决定人工语义 |
| `govrule` | **桥接**：判据 DSL、审批与交付、影子证据 | 不做会话编排、不持有运行时状态 |

## 总入口

```bash
python -m agent entry --list                 # 被治理仓与各自入口
python -m agent entry --repo allin           # 选路到 allin 的入口
python -m agent verify                       # 核对三仓的 agent.contract.yml
```

`agent` **不重新实现**任何被治理仓的能力；它只读取各仓的 `agent.contract.yml` 并校验，
然后给出「该走哪个仓、哪个命令」的确定答案。

## 布局（参考 superengine）

只做四件事：**契约、桥接、装配、门禁**，不含任何算法。

```
agent/contracts/   契约版本（不跟随任何一仓发版）
agent/bridges/     唯一定的读各仓契约的地方
agent/assembly.py  装配：三仓 + 契约 → 一张可校验的表（fail-loud）
agent/__main__.py  CLI：entry / verify / doctor
```

## 信任根

`trust/keys/` 放**公钥登记表**（一个指纹一个文件），验证方用它核对 run/receipt 签名：

```bash
govrule identity verify --record <file> --trust trust/keys
govrule receipt  verify --receipt <file> --trust trust/keys
```

签名者仓内的 `evidence/identity/public.json` 只用于自证；验证者应持有本目录的副本。
约定见 `trust/README.md`。

## 知识库

```bash
python -m agent kb --query "轮换 吊销" --budget 900
```

委派 `govrule kb search`：命中带 id/摘要/路径，agent 可回读原文再下结论。
索引由 `govrule kb build` 从 `docs/INDEX.md` 与手册派生，不另存事实。

## 例行复验

```bash
python -m agent audit --record              # 用 trust/keys 核对 run/receipt 签名，结果入 log
python -m agent audit --freshness-days 7    # 最近一次成功 audit 超过 7 天 → exit 1（停摆）
python -m agent audit --ca-review-days 30   # CA 锚 30 天内到期提示；已过期 → exit 1
```

`status` 看链条通不通（永远 exit 0）；`audit` 看签名成不成立（失败 exit 1）。
未签名的历史记录单列 `UNSIGNED`——不可验证不等于被篡改，但也不假装通过。

## 契约

- `manifest.yml`：本仓的身份、职责边界、消费的三个仓；
- 各被治理仓根下的 `agent.contract.yml`：声明角色、入口、拥有的面与禁止的面；
- `govrule` 的 `agent.entrypoint` 判据：核对契约不漂移。

消费者写契约、提供方实现能力、govrule 审批——沿用三仓已经验证的分工。

## 许可

MIT —— 与四仓中其他仓一致。详见 [LICENSE](LICENSE)。
