"""例行复验：用验证者信任根核对签名，不依赖签名者仓内的公钥。

与 `status` 的分工：
- status 看「链条通不通」（不做门禁、永远 exit 0）；
- audit 看「签名还成不成立」（失败即 exit 1）——它是一次检查，不是展示。

只调子仓 CLI：`govrule identity verify` / `govrule receipt verify`。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import json


def _py(repo: Path) -> str:
    exe = repo / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return str(exe) if exe.is_file() else sys.executable


def _say(repo: Path, *args: str) -> tuple[int, str]:
    p = subprocess.run([_py(repo), "-m", "govrule", *args], cwd=str(repo),
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=180)
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()


def run(govrule_repo: Path, trust_dir: Path, limit: int = 20) -> dict:
    targets: list[dict] = []
    runs_dir = govrule_repo / "evidence" / "runs"
    receipts_dir = govrule_repo / "evidence" / "receipts"

    # 不止看最近几条：默认 20，--limit 可调（调研：只扫 3 条会漏掉旧记录）
    for f in sorted(runs_dir.glob("*.json"))[-limit:]:
        rc, out = _say(govrule_repo, "identity", "verify", "--record", str(f),
                       "--trust", str(trust_dir))
        detail = out.splitlines()[-1] if out else ""
        targets.append({"kind": "run", "file": f.name,
                        "ok": rc == 0 or "无签名" in detail,
                        "unsigned": "无签名" in detail, "detail": detail})

    for f in sorted(receipts_dir.glob("*.json")):
        if f.name.endswith(".consume.json"):
            continue
        rc, out = _say(govrule_repo, "receipt", "verify", "--receipt", str(f),
                       "--trust", str(trust_dir))
        detail = out.splitlines()[-1] if out else ""
        targets.append({"kind": "receipt", "file": f.name,
                        "ok": rc == 0 or "无签名" in detail,
                        "unsigned": "无签名" in detail, "detail": detail})

    return {"trust": str(trust_dir), "checked": len(targets),
            "failed": [t for t in targets if not t["ok"]],
            "unsigned": [t for t in targets if t.get("unsigned")],
            "targets": targets}


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="audit", description="用验证者信任根核对签名")
    ap.add_argument("--trust", default="trust/keys")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--limit", type=int, default=20)
    args = ap.parse_args(argv)

    root = Path(__file__).resolve().parent.parent
    trust = (root / args.trust) if not Path(args.trust).is_absolute() else Path(args.trust)
    if not trust.exists():
        print(f"信任根不存在：{trust}", file=sys.stderr)
        return 2
    res = run(root.parent / "govrule", trust, args.limit)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        for t in res["targets"]:
            mark = "UNSIGNED" if t.get("unsigned") else ("OK  " if t["ok"] else "FAIL")
            print(f"{mark:<9} {t['kind']:<8} {t['file']:<34} {t['detail']}")
        print(f"== audit: {res['checked']} 项，失败 {len(res['failed'])}，"
              f"未签名 {len(res['unsigned'])}（未签名不等于被篡改，但不可验证）")
    return 0 if not res["failed"] else 1
