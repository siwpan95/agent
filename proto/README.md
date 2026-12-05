# proto/ —— 统一接口标准 v0（契约唯一真相）

> 立项：2026-12-06（P0）。标准全文见工作区《统一接口标准-v0-P0立项-2026-12-06.md》。

## 规矩（三条，其余都在标准里）

1. **本目录是唯一契约源**：消息类型/服务/字段编号只在这里定义；实现、Mock、文档、生成类型
   全部由 `buf generate` 派生——**手写第二份消息定义 = 违反「同一条事实只写一份」**。
2. **兼容规则机器执行**：只增字段不改序号；删除/重命名/改编号/改类型 = 破坏 → 必须升主版本
   （`buf breaking --against '.git#branch=main'` 会红）。
3. **生成物不入库**：`gen/` 进 .gitignore，CI 生成并发布（避免 diff 噪音与版本漂移）。

## 命令

```bash
buf lint                                   # 风格/命名/字段编号
buf breaking --against '.git#branch=main'  # 破坏性变更（删/改名/改号必红）
buf generate                               # → gen/py（类型）、gen/docs（文档）、mock 桩
```

## 内容

| 文件 | 说明 |
|---|---|
| `agent/peasy/v1/interface.proto` | **第一份**：agent ↔ peasy-ai（Chat/ToolCall/Usage） |
| `buf.yaml` | workspace + lint STANDARD + breaking FILE |
| `buf.gen.yaml` | Python 类型 + Markdown 文档生成配置 |

## 待办

- [ ] VM 装 buf（本机 GitHub 受限，走离线包或镜像）——`buf lint/breaking/generate` 三连验证
- [ ] CI（或 govrule 判据 `proto.contract`）接入 lint + breaking
- [ ] Mock 先行实例：从本契约生成 mock server，agent 侧对 mock 跑通一次
- [ ] 后续契约：govrule token / PKM 检索 / ai-dacao eval 三组接口渐次入 proto
