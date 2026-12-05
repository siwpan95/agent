"""agent.chain 的聚合与渲染测试（P9：控制面 selftest 补线）。

不依赖真实兄弟仓：`_cli` 子进程打桩，喂固定 JSON，验证订单链聚合语义——
gaps 三判据（缺 run / 缺 receipt / 有 receipt 但无 flow.deliver）与渲染可达性。
"""

from __future__ import annotations

import unittest
from unittest import mock

from agent import chain


def _order(oid: str) -> dict:
    return {"order_id": oid, "title": f"order {oid}", "state": "open"}


def _run(oid: str) -> dict:
    return {"order_id": oid, "run_id": f"r-{oid}", "verdict": "pass"}


def _receipt(oid: str) -> dict:
    return {"links": {"order_id": oid}, "subject": {"artifacts": [{"name": "a"}]}}


def _flow_deliver(oid: str) -> dict:
    return {"kind": "deliver", "order_id": oid}


class TestSnapshot(unittest.TestCase):
    def _patch_cli(self, orders=(), runs=(), receipts=(), flows=()):
        def fake_cli(repo, *args):
            # 真实调用形如 ("order", "list", "--json") / ("run-list", "--json")——
            # 按第一个参数分发（"--json" 尾巴不算）。
            head = args[0] if args else ""
            if head == "order":
                return list(orders)
            if head == "run-list":
                return list(runs)
            if head == "receipt":
                return list(receipts)
            if head == "flow":
                return list(flows)
            return []

        return mock.patch.object(chain, "_cli", side_effect=fake_cli)

    def test_full_chain_has_no_gaps(self):
        with self._patch_cli([_order("o1")], [_run("o1")],
                             [_receipt("o1")], [_flow_deliver("o1")]):
            snap = chain.snapshot(None)
        self.assertEqual(len(snap["chains"]), 1)
        self.assertEqual(snap["chains"][0]["gaps"], [])

    def test_missing_run_and_receipt_marks_both(self):
        # gap 是链式短路的：缺 receipt 时不再往下报 flow.deliver（实现语义）。
        with self._patch_cli([_order("o1")]):
            snap = chain.snapshot(None)
        self.assertEqual(snap["chains"][0]["gaps"], ["run", "receipt"])

    def test_receipt_without_deliver_marks_flow_gap(self):
        # 有 run 有 receipt 但没有 flow.deliver —— 交付链断在最后一段
        with self._patch_cli([_order("o1")], [_run("o1")], [_receipt("o1")]):
            snap = chain.snapshot(None)
        self.assertEqual(snap["chains"][0]["gaps"], ["flow.deliver"])

    def test_cli_failure_degrades_to_empty(self):
        # _cli 失败返回 None -> or [] 兜底：链不冒充存在
        with mock.patch.object(chain, "_cli", return_value=None):
            snap = chain.snapshot(None)
        self.assertEqual(snap["chains"], [])

    def test_unbound_runs_do_not_attach_to_orders(self):
        # run 没挂 order_id（空串）不并进任何订单链
        with self._patch_cli([_order("o1")], [{"run_id": "r-x", "verdict": "pass"}]):
            snap = chain.snapshot(None)
        self.assertEqual(snap["chains"][0]["gaps"][0], "run")


class TestRender(unittest.TestCase):
    def test_render_contains_order_and_gap_markers(self):
        with mock.patch.object(chain, "_cli", side_effect=lambda *a, **k: []):
            snap = chain.snapshot(None)
        snap["chains"] = [{"order_id": "o1", "title": "order o1", "state": "open",
                           "gaps": ["run"], "run_id": "", "verdict": "",
                           "receipt_id": "", "sha256": "", "deliveries": 0}]
        text = chain.render(snap)
        self.assertIn("o1", text)
        self.assertIn("run", text)


if __name__ == "__main__":
    unittest.main()
