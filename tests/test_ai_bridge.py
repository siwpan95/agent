"""`agent ai` 的接线测试（agent ↔ peasy-ai 的 OpenAI 兼容端点）。

用进程内 http.server 假服务验证协议、错误分类与输出形态——不依赖真 peasy-ai
（真机联调在 VM 做，此处守的是契约与失败语义）。
"""

from __future__ import annotations

import io
import json
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

from agent import ai_bridge


class _FakePeasy(BaseHTTPRequestHandler):
    reply = {"id": "chatcmpl-x", "model": "mock",
             "choices": [{"index": 0, "message": {"role": "assistant", "content": "pong"},
                          "finish_reason": "stop"}],
             "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4}}
    last_body = {}

    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("Content-Length") or 0)
        type(self).last_body = json.loads(self.rfile.read(n))
        data = json.dumps(self.reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):  # 静音
        pass


def _serve():
    srv = HTTPServer(("127.0.0.1", 0), _FakePeasy)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{srv.server_port}"


class TestAiBridge(unittest.TestCase):
    def test_chat_roundtrip(self):
        srv, url = _serve()
        try:
            data = ai_bridge.chat("ping", url=url, model="mock")
            self.assertEqual(data["choices"][0]["message"]["content"], "pong")
            self.assertEqual(_FakePeasy.last_body["model"], "mock")
            self.assertEqual(_FakePeasy.last_body["messages"][0]["content"], "ping")
        finally:
            srv.shutdown()

    def test_connection_refused_is_error(self):
        with self.assertRaises(ai_bridge.AiBridgeError):
            ai_bridge.chat("ping", url="http://127.0.0.1:1", timeout=2)

    def test_unreachable_exit_code_is_2(self):
        """连不上 = 环境错 exit 2（不是"判不了就当通过"）。"""
        A = SimpleNamespace(prompt="ping", url="http://127.0.0.1:1", model="mock",
                            token="", timeout=2, json=False)
        buf = io.StringIO()
        with redirect_stderr(buf):
            rc = ai_bridge.run(A)
        self.assertEqual(rc, 2)
        self.assertIn("连不上", buf.getvalue())

    def test_cli_prints_content_and_usage(self):
        srv, url = _serve()
        try:
            A = SimpleNamespace(prompt="ping", url=url, model="mock",
                                token="", timeout=10, json=False)
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                rc = ai_bridge.run(A)
            self.assertEqual(rc, 0)
            self.assertEqual(out.getvalue().strip(), "pong")
            self.assertIn("prompt=3", err.getvalue())
        finally:
            srv.shutdown()

    def test_json_mode_full_payload(self):
        srv, url = _serve()
        try:
            A = SimpleNamespace(prompt="ping", url=url, model="mock",
                                token="", timeout=10, json=True)
            out = io.StringIO()
            with redirect_stdout(out):
                rc = ai_bridge.run(A)
            self.assertEqual(rc, 0)
            payload = json.loads(out.getvalue())
            self.assertEqual(payload["id"], "chatcmpl-x")
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
