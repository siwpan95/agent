"""`agent tool` 的 gate 测试（A-3：工具执行通道）。

核心断言：**未知工具 fail closed、ask/deny 无批准必拒、allow 放行**——
这是「执行通道不可绕过」在 agent 侧的落地；peasy 侧还有一层同源策略。
"""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest import mock

from agent import tool_bridge

TOOLS = [
    {"name": "math_eval", "risk": "read", "policy": "allow", "description": "计算"},
    {"name": "http_get", "risk": "net", "policy": "ask", "description": "HTTP GET"},
    {"name": "danger", "risk": "write", "policy": "deny", "description": "拒绝"},
]


def _fake_run(extra, timeout=120.0):
    """:param extra: ["tool","list","--json"] / ["tool","call",name,...]"""
    if extra[:2] == ["tool", "list"]:
        return 0, json.dumps(TOOLS, ensure_ascii=False), ""
    if extra[:2] == ["tool", "call"]:
        name = extra[2]
        has_approval = "--approval" in extra
        if name == "danger":
            return 1, "", "denied by policy"
        if name == "http_get" and not has_approval:
            return 1, "", "approval required"
        return 0, json.dumps({"tool": name, "ok": True}), ""
    if extra[:2] == ["tool", "approve"]:
        return 0, json.dumps({"token": "tok-123", "tool": extra[2]}), ""
    return 2, "", f"unexpected {extra}"


class TestToolGate(unittest.TestCase):
    def setUp(self):
        self.addCleanup(mock.patch.stopall)
        mock.patch.object(tool_bridge, "_run", side_effect=_fake_run).start()

    def test_unknown_tool_fail_closed(self):
        with self.assertRaises(tool_bridge.ToolBridgeError) as ctx:
            tool_bridge.call_tool("rm_rf_everything")
        self.assertIn("未知工具", str(ctx.exception))

    def test_allow_runs_without_approval(self):
        code, data = tool_bridge.call_tool("math_eval", '{"expression":"1+1"}')
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])

    def test_ask_without_approval_rejected_by_agent_gate(self):
        """policy=ask 且无审批：agent 侧就拒（不依赖 peasy 的拒绝）。"""
        with self.assertRaises(tool_bridge.ToolBridgeError) as ctx:
            tool_bridge.call_tool("http_get", '{"url":"https://a.b"}')
        self.assertIn("需要审批令牌", str(ctx.exception))

    def test_ask_with_approval_forwarded(self):
        code, data = tool_bridge.call_tool("http_get", '{"url":"https://a.b"}', approval="tok-123")
        self.assertEqual(code, 0)

    def test_deny_always_rejected(self):
        with self.assertRaises(tool_bridge.ToolBridgeError):
            tool_bridge.call_tool("danger", "{}", approval="tok")

    def test_approve_returns_token(self):
        code, data = tool_bridge.approve_tool("http_get", '{"url":"https://a.b"}')
        self.assertEqual(code, 0)
        self.assertEqual(data["token"], "tok-123")

    def test_cli_list_output(self):
        A = SimpleNamespace(action="list", name=None, args="{}", approval="",
                            config="", dry_run=False, json=False)
        out = io.StringIO()
        with redirect_stdout(out):
            rc = tool_bridge.run(A)
        self.assertEqual(rc, 0)
        self.assertIn("math_eval", out.getvalue())
        self.assertIn("ask", out.getvalue())


if __name__ == "__main__":
    unittest.main()


class TestMissingBinary(unittest.TestCase):
    """不共享 setUp 的 _run mock —— 这里的断言是「真 _run 的 which 检查」。"""

    def test_missing_binary_message(self):
        with mock.patch.dict("os.environ", {"AGENT_PEASY_BIN": "no-such-peasy-bin-xyz"}):
            with self.assertRaises(tool_bridge.ToolBridgeError) as ctx:
                tool_bridge.list_tools()
            self.assertIn("找不到 peasy-ai", str(ctx.exception))
