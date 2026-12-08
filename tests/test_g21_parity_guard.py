"""g21 判据修复的负对照（2026-12-08）。

背景：allin 仓 .workbuddy/skills/ 被 WorkBuddy 用作通用技能库（96 目录，仅 17 治理专项），
E107「目录有台账无」变成 75 条假红 → 降为 W303 warn。
但判据不能因此失效：漏登仍必须由 E101/E103 拦住。本文件用变异测试钉死这一点。
"""
from __future__ import annotations

import contextlib
import io
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / "tools" / "gate" / "agent_parity.py"
SKILL = ROOT / ".workbuddy" / "skills" / "allin-governance-agent" / "SKILL.md"

pytestmark = pytest.mark.skipif(not SKILL.is_file(), reason="治理 SKILL.md 不在场")


def _run_gate() -> tuple[int, str]:
    p = subprocess.run([sys.executable, str(GATE)], cwd=str(ROOT),
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def _read() -> str:
    return SKILL.read_text(encoding="utf-8")


def _write(text: str) -> None:
    SKILL.write_text(text, encoding="utf-8", newline="")


def test_baseline_green(monkeypatch):
    rc, out = _run_gate()
    assert rc == 0, out[-800:]
    assert "g21 agent-parity: 绿" in out
    assert "blocking 0" in out
    # 平台技能差集必须只报 warn，不许再报 E107
    assert "W303" in out
    assert "[g21][E107]" not in out


def test_missing_governance_anchor_still_red():
    """E101：台账有、锚点无 → 仍判红（降级没放过真漏登）。"""
    original = _read()
    try:
        assert "<!-- route:c-drive-scan-clean -->" in original
        _write(original.replace("<!-- route:c-drive-scan-clean -->", "", 1))
        rc, out = _run_gate()
        assert rc == 1
        assert "E101" in out
    finally:
        _write(original)


def test_orphan_anchor_still_red():
    """E103：锚点有、台账无 → 仍判红。"""
    original = _read()
    try:
        _write(original + "\n<!-- route:ghost-skill -->\n")
        rc, out = _run_gate()
        assert rc == 1
        assert "E103" in out
    finally:
        _write(original)


def test_selfcheck_still_green():
    p = subprocess.run([sys.executable, str(GATE), "--selfcheck"], cwd=str(ROOT),
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert p.returncode == 0, (p.stdout or "")[-800:]
    assert "4/4 负对照通过" in (p.stdout or "")
