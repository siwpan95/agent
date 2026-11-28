"""装配：把「三个被治理仓 + 各自契约」装成一张可校验的表。

借鉴 superengine：装配期校验（fail-loud），运行期只读装配结果。
"""

from __future__ import annotations

from pathlib import Path

from .bridges import contract_state
from .contracts import CONTRACT_VERSIONS, SUPPORTED_ENTRY

MANAGED = ("allin", "allin-governance", "govrule")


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
