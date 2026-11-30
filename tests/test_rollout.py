"""rollout 状态机回归（控制面）。

从 govrule 迁入后改为全内嵌：判定（档位/分桶/熔断线/方向）、状态、
锁、CLI 都在本仓，不依赖任何其它仓的可达性。
"""
from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TestRolloutPersistence(unittest.TestCase):
    """状态持久化 + CI guarded 回滚：判定与状态真身都在本仓。"""

    def setUp(self):
        from agent import rollout
        self.rollout = rollout
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = Path(tmp.name) / "state" / "rollout.yml"

    def test_roundtrip_keeps_audit_fields(self):
        r = self.rollout
        st = r.RolloutState("g01.dead-root", percent=5, direction="forward",
                            last_step_at="2026-11-28T10:00:00+08:00",
                            guard_reason="new_divergence",
                            updated_at="2026-11-28T11:00:00+08:00")
        r.save_state(self.cfg, {"g01.dead-root": st})
        got = r.load_state(self.cfg)["g01.dead-root"]
        self.assertEqual(got, st)

    def test_missing_file_is_all_zero(self):
        self.assertEqual(self.rollout.load_state(self.cfg), {})
        st = self.rollout.RolloutState("x")
        self.assertEqual((st.percent, st.direction), (0, "forward"))

    def test_guard_drops_to_zero_and_audits(self):
        r = self.rollout
        r.advance(self.cfg, "g01.dead-root", now="2026-11-28T10:00:00+08:00")
        r.advance(self.cfg, "g01.dead-root", now="2026-11-28T11:00:00+08:00")
        self.assertEqual(r.load_state(self.cfg)["g01.dead-root"].percent, 5)
        st, changed = r.apply_guard(self.cfg, "g01.dead-root",
                                    new_divergence=True, now="2026-11-28T12:00:00+08:00")
        self.assertTrue(changed)
        self.assertEqual(st.percent, 0)
        self.assertIn("new_divergence", st.guard_reason)
        self.assertEqual(r.load_state(self.cfg)["g01.dead-root"].guard_reason,
                         "new_divergence")

    def test_guard_no_trigger_keeps_percent(self):
        r = self.rollout
        r.advance(self.cfg, "g01.dead-root")
        st, changed = r.apply_guard(self.cfg, "g01.dead-root", void_rate=0.10)
        self.assertFalse(changed)
        self.assertEqual(st.percent, 1)
        self.assertEqual(st.guard_reason, "")

    def test_guard_at_zero_still_audits(self):
        r = self.rollout
        st, changed = r.apply_guard(self.cfg, "g01.dead-root",
                                    ref_unavailable=True, now="2026-11-28T12:00:00+08:00")
        self.assertFalse(changed)
        self.assertEqual(st.percent, 0)
        self.assertEqual(r.load_state(self.cfg)["g01.dead-root"].guard_reason,
                         "ref_unavailable")

    def test_unknown_config_version_rejects(self):
        self.cfg.parent.mkdir(parents=True, exist_ok=True)
        self.cfg.write_text("version: 9\nrules: {}\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.rollout.load_state(self.cfg)

    def test_advance_stairs_and_caps(self):
        r = self.rollout
        seen = []
        for _ in range(8):
            seen.append(r.advance(self.cfg, "x").percent)
        self.assertEqual(seen, [1, 5, 10, 25, 50, 100, 100, 100])

    def test_reverse_pair_after_enable(self):
        r = self.rollout
        self.assertIsNone(r.reverse_pair("forward", "x"))
        st = r.enable_reverse(self.cfg, "x")
        pair = r.reverse_pair(st.direction, st.rule)
        self.assertEqual(pair, {"control": "dsl", "candidate": "ref", "rule": "x"})
        self.assertEqual(r.load_state(self.cfg)["x"].direction, "reverse")

    def test_cli_guard_exit_code(self):
        from agent.rollout import main as rollout_main
        r = self.rollout
        r.advance(self.cfg, "x")
        argv = ["--config", str(self.cfg), "guard", "--rule", "x", "--void-rate", "0.5"]
        self.assertEqual(rollout_main(argv), r.EXIT_BLOCKING)
        argv = ["--config", str(self.cfg), "guard", "--rule", "x"]
        self.assertEqual(rollout_main(argv), r.EXIT_OK)

    def test_embedded_semantics_no_cross_repo_call(self):
        """状态机判定内嵌：sticky 分桶 / 熔断 / 档位都在本仓，无跨仓依赖。"""
        r = self.rollout
        self.assertEqual(r.ROLLOUT_STEPS, (1, 5, 10, 25, 50, 100))
        for actor in ("a", "b", "c", "repo-42"):
            self.assertEqual(r.in_rollout("g01", actor, 5),
                             r.in_rollout("g01", actor, 5))  # sticky
        actors = [f"r{i}" for i in range(200)]
        self.assertTrue({a for a in actors if r.in_rollout("g01", a, 1)}
                        <= {a for a in actors if r.in_rollout("g01", a, 5)})
        self.assertEqual(r.guard_action(25, void_rate=0.3), 0)
        self.assertEqual(r.guard_action(25, void_rate=0.1), 25)
        self.assertIn("void_rate=0.30>0.20",
                      r.guard_reasons(void_rate=0.3))

    def test_validate_rejects_off_step_percent(self):
        r = self.rollout
        self.cfg.parent.mkdir(parents=True, exist_ok=True)
        self.cfg.write_text('version: 1\nrules:\n  "x":\n    percent: 7\n'
                            '    direction: "forward"\n', encoding="utf-8")
        ok, problems = r.validate(self.cfg)
        self.assertFalse(ok, "7% 不在档位序列，应判红")
        self.assertTrue(any("档位序列" in p for p in problems))


class TestRolloutLock(unittest.TestCase):
    """并发写锁：四个进程同时 advance，四次升档都必须落盘。"""

    def test_serialized_updates(self):
        import multiprocessing
        from agent import rollout as ro
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = Path(tmp.name) / "rollout.yml"
        ro.load_state(cfg)  # 初始化文件
        outs = [Path(tmp.name) / f"w{i}.txt" for i in range(4)]
        procs = [multiprocessing.Process(target=_lock_worker,
                                         args=(str(cfg), str(o)))
                 for o in outs]
        for p_ in procs:
            p_.start()
        for p_ in procs:
            p_.join(120)
        alive = [p_ for p_ in procs if p_.is_alive()]
        self.assertFalse(alive, f"{len(alive)} 个 worker 超时未退出")
        failures = [o.read_text(encoding="utf-8", errors="replace")
                    for o in outs if o.exists() and o.read_text(encoding="utf-8") != "ok"]
        missing = [str(o) for o in outs if not o.exists()]
        self.assertFalse(failures or missing,
                         f"worker 未正常完成（{len(failures)} 失败 / {len(missing)} 无回执）："
                         f"{(failures[0] if failures else '')[:400]}")
        states = ro.load_state(cfg)
        want = 25  # 0→1→5→10→25，丢任何一次都不会是 25
        self.assertEqual(states["x"].percent, want, "并发 advance 丢更新")

    def test_stale_lock_is_taken_over(self):
        from agent import rollout as ro
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = Path(tmp.name) / "rollout.yml"
        ro.load_state(cfg)
        lock = Path(str(cfg) + ".lock")
        lock.write_text("999999", encoding="utf-8")
        old = time.time() - 3600
        os.utime(lock, (old, old))
        state = ro.advance(cfg, "x", now="2026-11-29T00:00:00+08:00")
        self.assertEqual(state.percent, 1)
        self.assertFalse(lock.exists(), "接管后必须释放锁")


def _lock_worker(cfg: str, out: str):
    """子进程：升一档，把结果写回执；异常必须带回父进程。"""
    import traceback
    from pathlib import Path as _P
    import sys as _s
    root = str(_P(__file__).resolve().parents[1])
    if root not in _s.path:
        _s.path.insert(0, root)
    try:
        from agent import rollout as ro
        ro.advance(_P(cfg), "x", now="2026-11-28T00:00:00+08:00")
        _P(out).write_text("ok", encoding="utf-8")
    except BaseException:
        _P(out).write_text(traceback.format_exc(), encoding="utf-8")
        raise


class TestStateFileParsing(unittest.TestCase):
    """专用解析器：读不懂就报错，不猜（与零依赖纪律一致）。"""

    def test_unknown_top_level_rejects(self):
        from agent.rollout import load_state
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name) / "rollout.yml"
        p.write_text("version: 1\nbogus: 3\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            load_state(p)

    def test_tab_indent_rejects(self):
        from agent.rollout import load_state
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = Path(tmp.name) / "rollout.yml"
        p.write_text('version: 1\nrules:\n\t"x":\n', encoding="utf-8")
        with self.assertRaises(ValueError):
            load_state(p)


if __name__ == "__main__":
    unittest.main()
