"""总入口的「先想再动手」：知识、链条、契约三段合一。

边界（REC-074）：
- 只读：不缓存判定、不写回任何仓；
- 知识段落只给指针（id/摘要/路径），结论由调用者回读原文；
- 链条段落只报状态，不做通过/拒绝判定——判定是 govrule 的事。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import yaml

from .chain import snapshot


def _contracts(repos_root: Path) -> list[dict]:
    rows = []
    for repo in ("govrule", "allin", "allin-governance", "agent"):
        p = repos_root / repo / "agent.contract.yml"
        if not p.is_file():
            continue
        try:
            d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except Exception:                               # noqa: BLE001
            continue
        rows.append({"repo": repo, "role": d.get("role", ""),
                     "owns": d.get("owns", ""), "forbids": d.get("forbids", "")})
    return rows


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="brief", description="一段式上下文：知识 + 链条 + 契约")
    ap.add_argument("--topic", required=True)
    ap.add_argument("--budget", type=int, default=1200)
    args = ap.parse_args(argv)

    root = Path(__file__).resolve().parent.parent
    repos = root.parent

    print(f"# brief: {args.topic}\n")
    print("## 知识（指针，需回读原文）")
    from .kb import main as kb_main
    kb_main(["search", "--query", args.topic, "--budget", str(args.budget)])

    print("\n## 链条状态（只报状态，不判定）")
    snap = snapshot(repos / "govrule")
    print(f"orders {snap['counts']['orders']} / runs {snap['counts']['runs']} / "
          f"receipts {snap['counts']['receipts']} / flow {snap['counts']['flow_events']}")
    for ch in snap["chains"][:5]:
        print(f"  {ch['order_id']} {ch['state']} receipt={ch['receipt_id'] or '-'} "
              f"gaps={','.join(ch['gaps']) or '-'}")

    print("\n## 四仓契约（谁拥有什么）")
    for c in _contracts(repos):
        print(f"- {c['repo']}: {c['role']}\n  owns={c['owns']} | forbids={c['forbids']}")
    return 0
