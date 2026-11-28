"""链条视图：把 order → run → receipt → flow 串成一张表。

纪律（superengine「入口只编排」+ Argo 父应用教训）：
- **只调子仓 CLI**（`order/run-list/flow/receipt ... --json`），不 glob 目录、不读内部文件；
  谁对格式负责，谁就提供命令——入口层不猜格式。
- 每行一条链，缺口写 `-` 并标断在哪段；**断链不影响退出码**（入口不做门禁）。
- 不验签、不写仓、不推断、不给健康度分数。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def _py(repo: Path) -> str:
    exe = repo / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return str(exe) if exe.is_file() else sys.executable


def _cli(repo: Path, *args: str) -> list | None:
    """调子仓 CLI 并解析 JSON。失败返回 None（不抛、不猜）。"""
    try:
        p = subprocess.run([_py(repo), "-m", "govrule", *args], cwd=str(repo),
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120)
    except Exception:                                   # noqa: BLE001
        return None
    if p.returncode != 0:
        return None
    try:
        return json.loads(p.stdout)
    except Exception:                                   # noqa: BLE001
        return None


def _short(sha: str, n: int = 6) -> str:
    return (sha or "")[:n] or "-"


def snapshot(govrule_repo: Path) -> dict:
    orders = _cli(govrule_repo, "order", "list", "--json") or []
    runs = _cli(govrule_repo, "run-list", "--json") or []
    receipts = _cli(govrule_repo, "receipt", "list", "--json") or []
    flows = _cli(govrule_repo, "flow", "list", "--json") or []

    by_order_runs: dict[str, list] = {}
    for r in runs:
        by_order_runs.setdefault(r.get("order_id") or "", []).append(r)
    by_order_rec: dict[str, list] = {}
    for r in receipts:
        oid = (r.get("links") or {}).get("order_id") or ""
        by_order_rec.setdefault(oid, []).append(r)
    deliveries: dict[str, int] = {}
    for e in flows:
        if e.get("kind") == "deliver":
            oid = e.get("order_id") or ""
            deliveries[oid] = deliveries.get(oid, 0) + 1

    chains = []
    for o in orders:
        oid = o.get("order_id", "")
        rs = by_order_runs.get(oid, [])
        recs = by_order_rec.get(oid, [])
        last_run = rs[-1] if rs else None
        # 只认与本次订单绑定的回执；没有就标断
        rec = recs[-1] if recs else None
        art = ((rec or {}).get("subject") or {}).get("artifacts") or [{}]
        gaps = []
        if not last_run:
            gaps.append("run")
        if not rec:
            gaps.append("receipt")
        if rec and not deliveries.get(oid):
            gaps.append("flow.deliver")
        chains.append({
            "order_id": oid,
            "state": o.get("state", ""),
            "run_id": (last_run or {}).get("run_id", ""),
            "verdict": (last_run or {}).get("verdict", ""),
            "receipt_id": (rec or {}).get("receipt_id", ""),
            "sha256": _short(art[0].get("sha256", "")),
            "gaps": gaps,
        })

    unlinked = [r for r in receipts
                if ((r.get("links") or {}).get("order_id") or "") not in
                {o.get("order_id") for o in orders}]
    return {"chains": chains, "unlinked_receipts": [
        {"receipt_id": r.get("receipt_id"),
         "order_id": (r.get("links") or {}).get("order_id", "")} for r in unlinked],
        "counts": {"orders": len(orders), "runs": len(runs),
                   "receipts": len(receipts), "flow_events": len(flows)}}


def render(state: dict) -> str:
    c = state["counts"]
    head = (f"orders {c['orders']} / runs {c['runs']} / receipts {c['receipts']} / "
            f"flow events {c['flow_events']}")
    lines = [head, "", f"{'order':<22} {'state':<12} {'run':<22} {'verdict':<8} "
                       f"{'receipt':<22} {'sha256':<8} gaps"]
    for ch in state["chains"]:
        lines.append(f"{ch['order_id']:<22} {ch['state']:<12} "
                     f"{ch['run_id'] or '-':<22} {ch['verdict'] or '-':<8} "
                     f"{ch['receipt_id'] or '-':<22} {ch['sha256']:<8} "
                     f"{','.join(ch['gaps']) or '-'}")
    if not state["chains"]:
        lines.append("（订单库为空）")
    if state["unlinked_receipts"]:
        lines.append("")
        lines.append("未绑定订单的回执（不算链，也不隐藏）：")
        for r in state["unlinked_receipts"]:
            lines.append(f"  {r['receipt_id']}  links.order_id={r['order_id'] or '(空)'}")
    return "\n".join(lines)
