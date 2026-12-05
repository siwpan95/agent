"""双通道补丁 3：风险分级表的测试。

分级语义（与 peasy 的 4 风险名对齐）：
  read  -> auto      免计划审批
  net   -> log       执行并记录，免计划审批
  exec  -> approve   必须计划审批（plan_digest 绑定）
  pay   -> approve+  计划审批 + --confirm 二次确认
未知风险名 -> approve（fail closed，不因"不认识"而放行）。
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from agent import plan_approval as pa
from agent import tool_bridge


class TestRiskTiers(unittest.TestCase):
    def test_known_tiers(self):
        self.assertEqual(pa.risk_tier("read"), "auto")
        self.assertEqual(pa.risk_tier("net"), "log")
        self.assertEqual(pa.risk_tier("exec"), "approve")
        self.assertEqual(pa.risk_tier("pay"), "approve+")

    def test_unknown_risk_fails_closed(self):
        self.assertEqual(pa.risk_tier("rm-rf-everything"), "approve")
        self.assertTrue(pa.needs_plan_approval("rm-rf-everything"))

    def test_needs_plan_approval_matrix(self):
        self.assertFalse(pa.needs_plan_approval("read"))
        self.assertFalse(pa.needs_plan_approval("net"))
        self.assertTrue(pa.needs_plan_approval("exec"))
        self.assertTrue(pa.needs_plan_approval("pay"))
        self.assertTrue(pa.needs_human_confirm("pay"))
        self.assertFalse(pa.needs_human_confirm("exec"))

    def test_load_plan_requires_valid_risk(self):
        d = Path(tempfile.mkdtemp())
        p = d / "p.json"
        p.write_text(json.dumps({"action": "a", "args": {}}), encoding="utf-8")
        with self.assertRaises(ValueError) as ctx:
            pa.load_plan(p)
        self.assertIn("缺字段", str(ctx.exception))
        p.write_text(json.dumps({"action": "a", "args": {}, "risk": "LOL"}), encoding="utf-8")
        with self.assertRaises(ValueError) as ctx2:
            pa.load_plan(p)
        self.assertIn("不在分级表内", str(ctx2.exception))


class TestRiskGatedCall(unittest.TestCase):
    """经 agent tool call --plan 的真实路径：分级决定闸门。"""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        os.environ[pa.LEDGER_ENV] = str(self.dir / "ledger.jsonl")
        self.addCleanup(lambda: os.environ.pop(pa.LEDGER_ENV, None))
        self.addCleanup(mock.patch.stopall)
        # 让 peasy 侧调用打桩（此处只测闸门语义，不碰网络）
        mock.patch.object(tool_bridge, "call_tool",
                          return_value=(0, {"ok": True})).start()

    def _proposal(self, risk: str) -> str:
        p = self.dir / f"p-{risk}.json"
        p.write_text(json.dumps({"action": "http_get", "args": {"url": "https://example.com"},
                                 "risk": risk}), encoding="utf-8")
        return str(p)

    def _call(self, plan: str, approval: str = "", confirm: bool = False):
        A = SimpleNamespace(action="call", name=None, args="{}", approval=approval,
                            config="", dry_run=False, json=True, plan=plan, confirm=confirm)
        return tool_bridge.run(A)

    def _approve(self, plan: str) -> str:
        _, raw = pa.load_plan(plan)
        sha = pa.plan_digest(raw)
        pa.record_approval(sha, "http_get", "tok-" + sha[-8:], plan)
        return "tok-" + sha[-8:]

    def test_read_auto_no_approval_needed(self):
        rc = self._call(self._proposal("read"))
        self.assertEqual(rc, 0)

    def test_net_log_no_approval_needed(self):
        rc = self._call(self._proposal("net"))
        self.assertEqual(rc, 0)

    def test_exec_requires_plan_approval(self):
        rc = self._call(self._proposal("exec"))
        self.assertEqual(rc, 2)          # 无 approval → plan 绑定校验拒

    def test_exec_with_approval_passes(self):
        plan = self._proposal("exec")
        tok = self._approve(plan)
        self.assertEqual(self._call(plan, approval=tok), 0)

    def test_pay_requires_confirm(self):
        plan = self._proposal("pay")
        tok = self._approve(plan)
        self.assertEqual(self._call(plan, approval=tok), 2)          # 缺 --confirm
        self.assertEqual(self._call(plan, approval=tok, confirm=True), 0)


if __name__ == "__main__":
    unittest.main()
