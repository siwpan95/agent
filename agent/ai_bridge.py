"""agent ↔ peasy-ai 的 AI 接线（`agent ai`）——第一阶段的最小闭环。

形态选择（2026-12-06）：走 **peasy-ai 的 OpenAI 兼容 HTTP 端点**（`peasy-ai serve`），
理由：
* 这是**已发布的标准契约**（OpenAI chat completions 是公开标准，不是自造 DSL）；
* 零依赖客户端（urllib），agent 不把 peasy 的 12 层内核拖进自己的进程；
* 同一形态将来直接兼容任何 OpenAI 兼容后端（本机模型/远端服务不变代码）。

语义半边（幂等/权限/审计）不在本模块：一次对话不落副作用；带副作用的工具调用
必须走 govrule 判据 + 审批（阶段 B）。本模块只做「读/答」。
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

DEFAULT_URL = "http://127.0.0.1:8765"
DEFAULT_MODEL = "mock"


def chat(prompt: str, url: str = DEFAULT_URL, model: str = DEFAULT_MODEL,
         token: str = "", timeout: float = 60.0) -> dict:
    """一次对话（OpenAI 兼容）。返回原始响应 dict；失败抛 AiBridgeError。"""
    body = json.dumps({"model": model,
                       "messages": [{"role": "user", "content": prompt}]}).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{url.rstrip('/')}/v1/chat/completions",
                                 data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:500].decode("utf-8", errors="replace")
        raise AiBridgeError(f"HTTP {exc.code}：{detail}") from None
    except (urllib.error.URLError, OSError) as exc:
        raise AiBridgeError(f"连不上 {url}（peasy-ai serve 起了吗？）：{exc}") from None


class AiBridgeError(Exception):
    pass


def run(args) -> int:
    """`agent ai "<prompt>"` —— 打印回答；--json 输出完整响应。"""
    prompt = args.prompt
    if not prompt:
        prompt = sys.stdin.read().strip()
    if not prompt:
        print("[agent ai] 需要提示词（参数或 stdin）", file=sys.stderr)
        return 2
    try:
        data = chat(prompt, url=args.url, model=args.model,
                    token=args.token, timeout=args.timeout)
    except AiBridgeError as exc:
        print(f"[agent ai] {exc}", file=sys.stderr)
        return 2 if "连不上" in str(exc) else 1
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    choice = (data.get("choices") or [{}])[0]
    content = (choice.get("message") or {}).get("content", "")
    print(content)
    usage = data.get("usage") or {}
    if usage:
        print(f"\n[tokens prompt={usage.get('prompt_tokens')} "
              f"completion={usage.get('completion_tokens')} "
              f"model={data.get('model')}]", file=sys.stderr)
    return 0
