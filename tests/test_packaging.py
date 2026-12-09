"""打包完整性判据：wheel 必须覆盖仓内所有子包。

为什么要有这条（2026-12-09 实测事故）：
    1.4.0 的 `packages` 只写了 ["agent", "agent.bridges", "agent.contracts"]，
    漏了 `agent.expertise`。本机测试全绿——因为跑的是**源码**；
    而从 PyPI 装上跑 `agent expertise check` 直接：

        ImportError: cannot import name 'expertise' from 'agent'

    这与 govrule 2.2.1 的教训同型（发版包缺 `govrule.domains` 子包，
    本机绿是因为跑源码）。所以判据必须比对**声明**与**盘上实际**，
    而不是比对"我本机跑得通"。
"""
from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _declared_packages() -> list[str]:
    data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return list(data["tool"]["setuptools"]["packages"])


def _actual_packages() -> set[str]:
    """仓内所有含 __init__.py 的包（点分名）。"""
    found: set[str] = set()
    for init in ROOT.glob("agent/**/__init__.py"):
        rel = init.parent.relative_to(ROOT)
        found.add(".".join(rel.parts))
    return found


def test_all_subpackages_declared() -> None:
    """每个子包都必须在 pyproject 的 packages 里，否则 wheel 会缺它。"""
    declared = set(_declared_packages())
    actual = _actual_packages()
    missing = sorted(actual - declared)
    assert not missing, (
        f"pyproject packages 漏了子包：{missing}。"
        f"漏了会被打进 wheel 之外——从 PyPI 装出来 import 就崩（1.4.0 的 agent.expertise 即如此）。"
    )


def test_no_phantom_packages() -> None:
    """反过来：声明了但盘上没有的包也要报——那通常意味着目录被改名/删了。"""
    declared = set(_declared_packages())
    actual = _actual_packages()
    phantom = sorted(declared - actual)
    assert not phantom, f"pyproject packages 声明了不存在的包：{phantom}"
