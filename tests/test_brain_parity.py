"""治理大脑（g21 对账 + 渲染同步）——大脑 2026-11-30 迁入本仓后的常驻回归。

对账范围（tools/gate/agent_parity.py）：
  routes.yaml ⇄ SKILL.md 锚点 ⇄ GOVERNANCE 段锚点 ⇄ 两仓 skills 真身目录 ⇄ SPEC-204 声明数
渲染同步（preset/allin/refresh-gov-block.py --check）：
  GOVERNANCE 段（唯一手改源）渲染出的四形态副本必须全部 fresh。

前置：allin 仓与本仓同发布区（agent.contract.yml entrypoint 口径）。
allin 缺失时 skip 并显式报原因——SKIP ≠ 通过，不假装绿。
"""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLIN = ROOT.parent / "allin"


def _run(script: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, script, *args],
        cwd=str(ROOT), capture_output=True, text=True,
        encoding="utf-8", errors="replace", timeout=120,
    )


@unittest.skipUnless(
    (ALLIN / "docs" / "规范" / "SPEC-204-系统架构.md").is_file(),
    f"allin 仓不在预期位置（{ALLIN}）：SPEC-204 跨仓对账无分母，SKIP ≠ 通过",
)
class TestBrainParity(unittest.TestCase):
    def test_g21_parity_green(self):
        proc = _run("tools/gate/agent_parity.py")
        self.assertEqual(
            proc.returncode, 0,
            f"g21 对账红（exit {proc.returncode}）:\n{(proc.stdout or '')[-800:]}"
            f"\nstderr: {(proc.stderr or '')[-300:]}",
        )
        self.assertIn("drift 0", proc.stdout, "读数行 drift 必须 == summary 的 drift（两行不变量）")

    def test_render_sync_fresh(self):
        proc = _run("preset/allin/refresh-gov-block.py", "--check")
        self.assertEqual(
            proc.returncode, 0,
            f"渲染同步红（exit {proc.returncode}）:\n{(proc.stdout or '')[-600:]}",
        )


if __name__ == "__main__":
    unittest.main()
