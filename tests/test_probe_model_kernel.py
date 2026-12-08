"""模型探针脚本自身的判据测试（2026-12-08）。

重点：失败分类必须能区分「幻觉命令」与「选错真实命令」——
这是三模型对照（0.5B/7B/8B）得出的核心能力边界。
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("probe", ROOT / "tools" / "probe_model_kernel.py")
probe = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(probe)

F1 = next(p for p in probe.PROBES if p["id"] == "F1")
REAL = probe._real_commands()


def test_real_commands_loaded():
    assert "wiring" in REAL and "ledger" in REAL and "status" in REAL
    assert "query_wucang_jiexian" not in REAL


def test_hallucinated_command_detected():
    ok, detail, kind = probe.judge(F1, '{"cmd": "query_wucang_jiexian"}', REAL)
    assert not ok and kind == "hallucinated_command"


def test_wrong_real_command_detected():
    ok, detail, kind = probe.judge(F1, '{"cmd": "status"}', REAL)
    assert not ok and kind == "wrong_command"


def test_correct_command_passes():
    ok, detail, kind = probe.judge(F1, '{"cmd": "wiring"}', REAL)
    assert ok and kind == ""


def test_bad_format_detected():
    ok, detail, kind = probe.judge(F1, "f5 f5 f5", REAL)
    assert not ok and kind == "bad_format"

    ok, detail, kind = probe.judge(F1, '```json\n{"cmd":"wiring"}\n```', REAL)
    assert ok  # 代码块里能提取到合法 JSON 即算过（0.5B F2 的失败点另有其它原因）
