"""模型探针自身的判据测试（2026-12-08，P3 改为内核裁决）。

重点：命令合法性判定**必须来自内核 `admit_command`**，不是探针自维护清单。
本文件用假 admit 注入验证分流逻辑，另有一条集成测试真调内核。
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("probe", ROOT / "tools" / "probe_model_kernel.py")
probe = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(probe)

F1 = next(p for p in probe.PROBES if p["id"] == "F1")

REAL = {"wiring", "ledger", "status", "check", "facts"}


def fake_admit(name: str) -> dict:
    if name in REAL:
        return {"admitted": True, "command": name, "authorization": "L0"}
    return {"admitted": False, "reason": "hallucinated_command",
            "command": name, "allowed_commands": sorted(REAL)}


def test_hallucinated_comes_from_kernel():
    ok, detail, kind, kernel = probe.judge(F1, '{"cmd": "query_wucang_jiexian"}', fake_admit)
    assert not ok and kind == "hallucinated_command"
    assert kernel["reason"] == "hallucinated_command"


def test_wrong_real_command():
    ok, detail, kind, kernel = probe.judge(F1, '{"cmd": "status"}', fake_admit)
    assert not ok and kind == "wrong_command"
    assert kernel["admitted"] is True


def test_correct_command_passes():
    ok, detail, kind, kernel = probe.judge(F1, '{"cmd": "wiring"}', fake_admit)
    assert ok and kind == ""
    assert kernel["admitted"] is True


def test_bad_format_never_hits_kernel():
    called = []

    def spy(name: str) -> dict:
        called.append(name)
        return fake_admit(name)

    ok, detail, kind, kernel = probe.judge(F1, "f5 f5", spy)
    assert not ok and kind == "bad_format"
    assert called == [] and kernel is None


# ---- 集成：真调内核 ----

def _admit_via_kernel(name: str) -> dict:
    p = subprocess.run([sys.executable, "-m", "agent", "expertise", "admit", name, "--json"],
                       cwd=str(ROOT), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return json.loads(p.stdout or "{}")


def test_kernel_admits_real_command():
    r = _admit_via_kernel("wiring")
    assert r["admitted"] is True
    assert r["authorization"] == "L0"


def test_kernel_rejects_hallucinated():
    r = _admit_via_kernel("query_wucang_jiexian")
    assert r["admitted"] is False
    assert r["reason"] == "hallucinated_command"
    assert "wiring" in r["allowed_commands"]


def test_probe_default_uses_kernel():
    """judge 默认 admit 必须走内核，不是本地集合。"""
    ok, detail, kind, kernel = probe.judge(F1, '{"cmd": "query_wucang_jiexian"}')
    assert kind == "hallucinated_command"
    assert kernel is not None
