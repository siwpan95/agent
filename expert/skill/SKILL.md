---
name: agent-expertise
description: 跨平台的 agent 五仓控制面决策入口：把自然语言意图路由到 agent CLI 子命令，按退出码报红绿，本地幂等回写，逐项拦截高危动作。当用户提到 agent 总控、五仓/七仓、接线、退出码判读、月账、能力探活、审计链、任务编排、掌权状态机，或任何需要「这句话该跑哪条 agent 命令 / 这条命令算绿还是红」的判断时使用。不适用于 allin 工作区治理检查（那是治理 skill 的职责）。
license: MIT-0
metadata:
  version: "1.0.0"
  generated_by: agent expertise check --write
  source: expertise.yml
  routing_digest: sha256:be567967ad0b
  kernel: python -m agent expertise
  model_protocol: "OpenAI-compatible /v1/chat/completions"
---

# agent 五仓控制面（决策内核）

> **本文件是渲染产物，禁止手改。** 改决策语义只改 `<REPOS_ROOT>/agent/expertise.yml`，
> 再跑 `python -m agent expertise check --write`。手改会被 `--check` 判红（exit 1）。

## 启动契约（任何取证之前必做）

1. 先确认内核可用：`python -m agent expertise check`（应输出 OK 与 sha256）。
2. 决策一律走 `python -m agent expertise route/authorize/verdict/guard`，
   **不要在提示词里凭记忆判**——真身在 `expertise.yml`，表会随版本变。
3. 执行仍走 `python -m agent <子命令>`；退出码是唯一结论来源。

## 五步工作法

1. **路由**：`agent expertise route "<用户原话>" --json` → 得命令 + 授权级。
2. **定级**：`agent expertise authorize <命令> --args <argv> --json`。
3. **自证**：跑 `python -m agent <命令>` 前先确认解释器与仓根（boot 三行）。
4. **执行 + 判读**：`agent expertise verdict <命令> <退出码> --json`。
5. **回传**：结论 / 证据 / 解读 / 未验证 四段，缺一段不算回传。

## 授权三级

- **L0**：只读：G4 白名单 7 项、各仓只读视图、判据类（带 --check）。直接跑；判据类退出码即结论。
- **L1**：本地幂等回写：只写本机生成物或本地状态机，不触远端/不跨机/不改判据本体。跑前后 diff + 复跑判据。
- **L2**：逐项确认：提交/推送/删除/结构变更/密钥/外发/判据指纹重钉。走 G5 四步，未逐项确认不动手。
- **L3**：禁止：无授权一律不做也不提议。见 forbidden。

## 只读白名单（可直接跑，7 项）

- `entry`
- `status`
- `facts`
- `brief`
- `kb`
- `capabilities`
- `wiring`

## 判读三处陷阱（写死，不许放宽）

1. capabilities 裸跑打印 [FAIL] 却 exit 0；判红只认 capabilities --check。
2. 只读视图 exit 0 不等于判据通过：status / hosts / brief 的 0 只说明读到了。
3. 未知退出码、或两种归因并存（boot 10-13 vs CLI 0-3）→ 按写操作处理并复跑自证。

## 高危四步（命中即停，逐项确认）

1. **列范围** — 跑 git status --short 与 git diff --stat，编成编号清单整段贴出
2. **逐项确认** — 等用户对每个编号单独答复；'都确认了'/'你懂的'不构成确认
3. **执行** — 只执行已确认编号，未确认项原样留下并列出
4. **IN_SYNC 核** — 推送类跑 git ls-remote 取远端 sha 与本地 HEAD 比对，一致报绿

## 边界

- 本 skill 只承载**流程知识**；仓根解析、解释器、授权闸门、判据归因由 agent 内核管。
- 换平台不换内核：任何兼容 Agent Skills V1.0 的客户端加载本文件后，
  都通过 `python -m agent expertise` 调动同一份决策，不复制逻辑到提示词。
- 模型可插拔：默认自研小水管，可换 OpenAI 兼容端点真大模型；采纳权永远在用户。
