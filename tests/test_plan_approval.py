"""双通道补丁 2：plan_digest 审批绑定的测试。

核心断言（双通道「批准绑定内容而非会话」）：
* 计划内容任意一字节变化 → plan_digest 变 → 批准作废；
* 令牌没有计划审批记录 → 拒（不能拿裸令牌绕过计划绑定）。
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from agent import plan_approval as pa

PROPOSAL = {
    "id": "p-001",
    "action": "http_get",
    "args": {"url": "https://example.com"},
    "target": "example.com",
    "risk": "net",
    "evidence": [{"source": "docs/x.md", "digest": "sha256:abc"}],
    "stop": "wait-approval",
}


class TestPlanApproval(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        os.environ[pa.LEDGER_ENV] = str(self.dir / "plan-approvals.jsonl")
        self.addCleanup(lambda: os.environ.pop(pa.LEDGER_ENV, None))
        self.proposal = self.dir / "proposal.json"
        self.proposal.write_text(json.dumps(PROPOSAL, ensure_ascii=False, indent=2),
                                 encoding="utf-8")

    def _approve(self, token="peasy1.faketoken"):  # gov-credentials: allow（测试夹具）
        _, raw = pa.load_plan(self.proposal)
        sha = pa.plan_digest(raw)
        pa.record_approval(sha, PROPOSAL["action"], token, str(self.proposal))
        return sha, token

    def test_digest_deterministic(self):
        _, raw = pa.load_plan(self.proposal)
        self.assertEqual(pa.plan_digest(raw), pa.plan_digest(raw))
        self.assertTrue(pa.plan_digest(raw).startswith("sha256:"))

    def test_binding_ok_when_unchanged(self):
        sha, token = self._approve()
        pa.verify_plan_binding(token, sha)   # 不抛 = 通过

    def test_one_byte_change_voids_approval(self):
        sha, token = self._approve()
        # 改一字节（target 加一个字符）→ digest 变 → 批准作废
        altered = dict(PROPOSAL, target="example.com/")
        self.proposal.write_text(json.dumps(altered, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
        _, raw = pa.load_plan(self.proposal)
        new_sha = pa.plan_digest(raw)
        self.assertNotEqual(sha, new_sha)
        with self.assertRaises(ValueError) as ctx:
            pa.verify_plan_binding(token, new_sha)
        self.assertIn("计划已变", str(ctx.exception))

    def test_unknown_token_rejected(self):
        with self.assertRaises(ValueError) as ctx:
            pa.verify_plan_binding("peasy1.never-issued", "sha256:" + "0" * 64)
        self.assertIn("没有计划审批记录", str(ctx.exception))

    def test_plan_requires_action_and_args(self):
        bad = self.dir / "bad.json"
        bad.write_text(json.dumps({"id": "x"}), encoding="utf-8")
        with self.assertRaises(ValueError) as ctx:
            pa.load_plan(bad)
        self.assertIn("缺字段", str(ctx.exception))

    def test_ledger_append_only(self):
        self._approve("tok-a")
        self._approve("tok-b")
        lines = (self.dir / "plan-approvals.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 2)


if __name__ == "__main__":
    unittest.main()
