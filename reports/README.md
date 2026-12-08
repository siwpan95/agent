# reports/ —— 模型 × 决策内核 评测留档

| 文件 | 内容 | 口径 |
|---|---|---|
| `probe-qwen2.5-0.5b-instruct-2026-12-08.json` | 本地 Qwen2.5-0.5B-Instruct 对 6 类决策探针的通过情况 | `tools/probe_model_kernel.py` 实跑；4/6 通过 |

## 判读

- 通过：system（判读/授权口径）2/2、multi_turn 1/1、refuse 1/1 —— 模型能学会内核口径。
- 失败：format（JSON 命令映射）0/2 —— 模型会幻觉出不存在的子命令（`agent flood check`）、裹 markdown 代码块。
- **结论**：路由/授权/判读的确定性判定必须留在 `agent/expertise` 内核；模型只做自然语言入口与草稿，不做结构化决策体。
- 复跑：`python tools/model_serve.py --model <Instruct 快照> --port 8765` 另起终端，`E:/Python314/python.exe tools/probe_model_kernel.py --url http://127.0.0.1:8765 --model qwen2.5-0.5b-instruct --json`。

> 数字是 2026-12-08 本机实测时点值；换模型/换量化/换参数即失效，以当场实跑为准。
