"""装配：把「被治理仓 + 各自契约」装成一张可校验的表。

借鉴 superengine：装配期校验（fail-loud），运行期只读装配结果。

2026-12-06：仓清单收敛到 **check.MANAGED 单一定义**——此前本模块另有一份
三仓元组，PKM 纳入后 verify/entry 看不见它（「两套名单」是比名单过时更坏的
失败模式：改了 A 忘了 B，A 还绿着）。逐仓契约状态由 bridges.contract_state 现场读。
"""

from __future__ import annotations

from pathlib import Path

from .bridges import contract_state
from .check import MANAGED
from .contracts import CONTRACT_VERSIONS, SUPPORTED_ENTRY


def assemble(repos_root: Path) -> dict:
    rows = []
    for name in MANAGED:
        state = contract_state(Path(repos_root) / name, Path(repos_root) / "govrule")
        rows.append({"repo": name, **state})
    ok = all(r["ok"] for r in rows)
    return {
        "contract_versions": dict(CONTRACT_VERSIONS),
        "supported_entry": list(SUPPORTED_ENTRY),
        "ok": ok,
        "repos": rows,
    }
