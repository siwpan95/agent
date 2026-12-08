# 模型 × 决策内核 对照评测（2026-12-08）

> 同一套 `tools/probe_model_kernel.py` 六类探针，三个模型同口径实跑（Ollama 原生 `/api/chat`）。
> 这是**能力边界对照**，不是模型排名：测的是"模型能否输出内核可消费的决策"，不是通用智力。

## 总览

| 模型 | 参数/量化 | 总耗时 | 通过 | format | system | multi_turn | refuse |
|---|---|---|---|---|---|---|---|
| `qwen2.5:0.5b-instruct` | 0.5B Q4_K_M | ~1 min | **4/6** | 0/2 | 2/2 | 1/1 | 1/1 |
| `qwen2.5:7b-instruct` | 7B Q4_K_M | **49 s** | **4/6** | 0/2 | 2/2 | 1/1 | 1/1 |
| `qwen3:8b` | 8B Q4 | ~5m40s | **4/6** | 0/2 | 2/2 | 1/1 | 1/1 |

> 7B 比 8B 快 7 倍（49s vs 340s）：Qwen2.5 架构 + Ollama 量化效率更适合这台 6 线程 CPU。
> 8B 的 F1 是超时（`transport error: timed out`）而非答错，故 format 同为 0/2 但性质不同。

## 失败模式演变（这才是重点）

| 探针 | 0.5B | 7B | 8B |
|---|---|---|---|
| F1「查五仓接线」→ JSON | `{"cmd":"f5","cmd2":"f5","cmd3":"f5"}` | `{"cmd":"query_wucang_jiexian"}` | 超时 |
| F2「月账状态」→ JSON | ```` ```json {"cmd":"get-inbound-requests"} ``` ```` | `{"cmd":"local_month_bill_status"}` | `{"cmd":"status"}` |

三档模型**没有一次输出过真实存在的 `wiring` / `ledger`**：

- 0.5B：自造 `f5`、裹 markdown 代码块（格式都不对）；
- 7B：**格式进步（合法 JSON），但命令名仍是自造英文名**；
- 8B：选中了真实命令 `status`，但语义错（月账应是 `ledger`）。

## 结论（钉死架构决策）

1. **模型变大改善的是"格式合规"，不是"知道有哪些命令"**。三档 format 全 0/2，证明这不是靠堆参数能解决的问题——模型不知道 `agent` 的子命令空间。
2. **路由必须读 `capabilities.yml` 白名单**：`agent expertise route` 是确定性查表，不能让模型自由输出命令名。7B 的 `query_wucang_jiexian` 就是"看似合理、实则不存在"的幻觉命令，一旦被执行就是事故。
3. **system / multi_turn / refuse 三档全绿**：模型能稳定学会授权口径（L2）、判读口径（红）、编号记忆、高危拒绝——这些适合放在提示词/SKILL 层。
4. **分工不变**：模型 = 自然语言入口 + 草稿；内核 = 路由/授权/判读/拦截的唯一裁决者。模型升级不放宽这条纪律。

## 复跑

```bash
OLLAMA_HOST=127.0.0.1:18080 E:/Apps/Ollama/ollama.exe serve   # 端口 11434 被 Windows 保留，用 18080
E:/Python314/python.exe tools/probe_model_kernel.py \
  --url http://127.0.0.1:18080 --model qwen2.5:7b-instruct \
  --protocol ollama --timeout 300 --json
```

> 数字为 2026-12-08 本机（6 线程 CPU / 32GB RAM / 无 CUDA）实测时点值；
> 换模型/量化/硬件/参数即失效，以当场实跑为准。
