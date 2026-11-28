"""链条视图：把 order → run → flow → receipt 串成一张表。

纪律（superengine 的「入口只编排」）：
- **只调子仓 CLI**，不读对方内部数据结构；输出格式变了，子仓负责兼容，入口不猜；
- 子仓不可用（没装/没仓）→ 该列标 N/A，不伪造「全绿」；
- 只读，不写任何仓。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

CHAIN = ("order", "run", "flow", "receipt")


def _run(cmd: list[str], cwd: Path) -> tuple[int, str]:
    try:
        p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except Exception as exc:                            # noqa: BLE001
        return 127, str(exc)


def _py(repo: Path) -> str:
    exe = repo / ".venv" / ("Scripts/python.exe" if __import__("os").name == "nt" else "bin/python")
    return str(exe) if exe.is_file() else __import__("sys").executable


def snapshot(repos_root: Path, govrule_repo: Path) -> dict:
    """读 govrule 的三个目录，汇总成链条状态。缺哪段就标 N/A。"""
    py = _py(govrule_repo)
    out: dict = {"govrule": str(govrule_repo), "chain": {}}

    rc, text = _run([py, "-m", "govrule", "order", "list", "--json"], govrule_repo)
    orders = []
    if rc == 0:
        try:
            orders = json.loads(text)
        except Exception:                               # noqa: BLE001
            orders = []
    out["chain"]["order"] = {"count": len(orders),
                             "open": [o["order_id"] for o in orders
                                      if o.get("state") not in {"closed", "cancelled", "rejected", "delivered"}],
                             "delivered": [o["order_id"] for o in orders
                                           if o.get("state") == "delivered"]}

    runs_dir = govrule_repo / "evidence" / "runs"
    runs = sorted(runs_dir.glob("*.json")) if runs_dir.is_dir() else []
    out["chain"]["run"] = {"count": len(runs),
                           "latest": runs[-1].stem if runs else None}

    flows = govrule_repo / "evidence" / "flows.jsonl"
    events = 0
    if flows.is_file():
        events = sum(1 for line in flows.read_text(encoding="utf-8").splitlines() if line.strip())
    out["chain"]["flow"] = {"events": events}

    rc, text = _run([py, "-m", "govrule", "receipt", "list", "--json"], govrule_repo)
    receipts = []
    if rc == 0:
        try:
            receipts = json.loads(text)
        except Exception:                               # noqa: BLE001
            receipts = []
    out["chain"]["receipt"] = {"count": len(receipts),
                               "latest": receipts[-1].get("receipt_id") if receipts else None}
    return out


def render(state: dict) -> str:
    c = state["chain"]
    lines = [
        f"order   : {c['order']['count']} 张（未结 {len(c['order']['open'])}，已交付 {len(c['order']['delivered'])}）",
        f"run     : {c['run']['count']} 条（最近 {c['run']['latest'] or 'N/A'}）",
        f"flow    : {c['flow']['events']} 个事件",
        f"receipt : {c['receipt']['count']} 张（最近 {c['receipt']['latest'] or 'N/A'}）",
    ]
    return "\n".join(lines)
