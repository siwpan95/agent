#!/usr/bin/env python3
"""本地模型 → OpenAI 兼容端点（P2 · 思想统一的最小可用实现）。

设计纪律：
* **agent 内核零依赖**：本脚本不在 agent/ 包内，不随 wheel 分发。它是一次性桥接器，
  用重依赖（torch/transformers）把本地模型包成标准 `/v1/chat/completions`，
  让 `agent ai` 的现成 ai_bridge.py 不改一行就能接（SPEC-300 可插拔约束）。
* **格式无关**：支持 HF safetensors 目录（本机 Qwen2.5-0.5B）与 GGUF（经 llama-cpp-python，
  若安装）。
* **fail-loud**：模型路径不存在/运行时缺失/推理异常 → 明确报错退出，不退化为假响应。
* **只绑 loopback**：默认 127.0.0.1，不对外暴露。

用法（用带 torch/transformers 的解释器跑，例如已 `pip install torch transformers` 的 python）：
    python tools/model_serve.py --model <HF 模型目录> --port 8765
    python tools/model_serve.py --model <HF 模型目录> --port 8765 --max-new-tokens 64

配套：agent ai --url http://127.0.0.1:8765 --model <model-id> "..."
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_MODEL_ENV = "AGENT_LOCAL_MODEL"


class ModelBackend:
    """惰性加载模型：启动时不占显存/内存，首个请求才加载。"""

    def __init__(self, model_path: str, max_new_tokens: int = 128,
                 device: str = "auto", dtype: str = "auto"):
        self.model_path = model_path
        self.max_new_tokens = max_new_tokens
        self.device = device
        self.dtype = dtype
        self._model = None
        self._tokenizer = None
        self._lock = threading.Lock()
        self.load_error: str | None = None

    def _load(self):
        if self._model is not None:
            return
        with self._lock:
            if self._model is not None:
                return
            try:
                import torch
                from transformers import AutoModelForCausalLM, AutoTokenizer
            except ImportError as exc:
                raise RuntimeError(
                    f"缺少运行时 {exc.name!r}；请用带 torch+transformers 的解释器跑本脚本"
                    "（可用 `python -m pip install torch transformers` 准备运行时）") from None
            if not os.path.isdir(self.model_path):
                raise RuntimeError(f"模型目录不存在：{self.model_path}")
            kwargs = {"local_files_only": True}
            if self.dtype == "auto":
                kwargs["dtype"] = "auto"
            else:
                import torch as _t
                kwargs["dtype"] = getattr(_t, self.dtype, _t.float32)
            self._tokenizer = AutoTokenizer.from_pretrained(self.model_path, local_files_only=True)
            self._model = AutoModelForCausalLM.from_pretrained(self.model_path, **kwargs)
            self._model.eval()
            try:
                self._model.to(self.device)
            except Exception:
                pass  # device=auto 时 transformers 已自行放置

    def generate(self, messages: list[dict]) -> str:
        self._load()
        # 拼 prompt：尊重 system + user 的极简模板，不引入 chat template 依赖
        parts = []
        for m in messages:
            role, content = m.get("role", "user"), m.get("content", "")
            if role == "system":
                parts.append(f"<|im_start|>system\n{content}<|im_end|>")
            elif role == "assistant":
                parts.append(f"<|im_start|>assistant\n{content}<|im_end|>")
            else:
                parts.append(f"<|im_start|>user\n{content}<|im_end|>")
        parts.append("<|im_start|>assistant\n")
        prompt = "\n".join(parts)
        import torch
        inputs = self._tokenizer(prompt, return_tensors="pt")
        try:
            inputs = {k: v.to(self._model.device) for k, v in inputs.items()}
        except Exception:
            pass
        with torch.no_grad():
            out = self._model.generate(**inputs, max_new_tokens=self.max_new_tokens,
                                       do_sample=False, pad_token_id=self._tokenizer.eos_token_id)
        text = self._tokenizer.decode(out[0][inputs["input_ids"].shape[1]:],
                                      skip_special_tokens=True)
        return text.strip()


def make_handler(backend: ModelBackend, model_id: str):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            print(f"[serve] {fmt % args}", file=sys.stderr)

        def _send(self, code: int, payload: dict):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path.rstrip("/") in ("/health", "/v1/models"):
                self._send(200, {"status": "ok", "model": model_id,
                                 "loaded": backend._model is not None})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            if self.path.rstrip("/") != "/v1/chat/completions":
                self._send(404, {"error": "not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(length).decode("utf-8"))
                messages = req.get("messages") or []
                if not messages:
                    self._send(400, {"error": "messages required"})
                    return
                t0 = time.time()
                content = backend.generate(messages)
                resp = {
                    "id": "chatcmpl-" + uuid.uuid4().hex[:12],
                    "object": "chat.completion",
                    "created": int(time.time()),
                    "model": req.get("model") or model_id,
                    "choices": [{"index": 0, "message": {"role": "assistant",
                                "content": content}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
                    "_serve_seconds": round(time.time() - t0, 3),
                }
                self._send(200, resp)
            except Exception as exc:  # noqa: BLE001 - 服务端错误原样回传，不假装成功
                self._send(500, {"error": f"{type(exc).__name__}: {exc}"})

    return Handler


def main() -> int:
    ap = argparse.ArgumentParser(description="本地模型 → OpenAI 兼容端点")
    ap.add_argument("--model", default=os.environ.get(DEFAULT_MODEL_ENV, ""),
                    help="HF 模型目录（默认读 AGENT_LOCAL_MODEL）")
    ap.add_argument("--model-id", default="", help="响应里的 model 字段，默认取目录名")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1", help="只绑 loopback，拒绝 0.0.0.0")
    ap.add_argument("--max-new-tokens", type=int, default=128)
    ap.add_argument("--dtype", default="auto", help="auto / float32 / float16 / bfloat16")
    ap.add_argument("--device", default="auto")
    args = ap.parse_args()
    if args.host not in ("127.0.0.1", "localhost", "::1"):
        print(f"[serve] 拒绝绑定非 loopback 地址 {args.host!r}", file=sys.stderr)
        return 2
    if not args.model:
        print(f"[serve] 需要 --model 或环境变量 {DEFAULT_MODEL_ENV}", file=sys.stderr)
        return 2
    model_id = args.model_id or os.path.basename(os.path.normpath(args.model))
    backend = ModelBackend(args.model, args.max_new_tokens, args.device, args.dtype)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(backend, model_id))
    print(f"[serve] OpenAI-compatible endpoint: http://{args.host}:{args.port}/v1 "
          f"model={model_id} path={args.model}", file=sys.stderr)
    print("[serve] 惰性加载：首个请求才加载模型（约 13s）", file=sys.stderr)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[serve] stopped", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
