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

import datetime as _dt
import json


def _py(repo: Path) -> str:
    exe = repo / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return str(exe) if exe.is_file() else sys.executable


def _say(repo: Path, *args: str) -> tuple[int, str]:
    p = subprocess.run([_py(repo), "-m", "govrule", *args], cwd=str(repo),
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=180)
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()


def _log_path(repo: Path) -> Path:
    return repo / "trust" / "audit-log.jsonl"


def record(repo: Path, res: dict) -> Path:
    p = _log_path(repo)
    p.parent.mkdir(parents=True, exist_ok=True)
    entry = {"at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
             "checked": res["checked"], "failed": len(res["failed"]),
             "unsigned": len(res["unsigned"]), "ok": not res["failed"]}
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + chr(10))
    return p


def ca_review(repo: Path, warn_days: int) -> dict:
    """CA 锚复审到期检查：分「已过期」「即将到期」「正常」三档。

    只读索引，不联网、不续期。复审过期 = 信任升级的依据失效，
    所以它算失败；即将到期只提示，不阻断。
    """
    idx_path = repo / "trust" / "ca" / "index.json"
    if not idx_path.is_file():
        return {"ok": False, "reason": f"缺 {idx_path}"}
    try:
        entries = json.loads(idx_path.read_text(encoding="utf-8")).get("entries", [])
    except Exception as exc:                            # noqa: BLE001
        return {"ok": False, "reason": f"索引不可读：{exc}"}
    today = _dt.date.today()
    overdue, soon, ok, missing = [], [], [], []
    for e in entries:
        due = (e.get("review_due") or "").strip()
        if not due:
            missing.append({"file": e.get("file"), "reason": "缺 review_due"})
            continue
        try:
            d = _dt.date.fromisoformat(due)
        except Exception:                               # noqa: BLE001
            missing.append({"file": e.get("file"), "reason": f"review_due 不可解析：{due}"})
            continue
        days = (d - today).days
        row = {"file": e.get("file"), "review_due": due, "days": days}
        # 当天算 DUE（还没过），严格小于今天才是 OVERDUE
        (overdue if days < 0 else soon if days <= warn_days else ok).append(row)
    soon.sort(key=lambda r: r["days"])
    # 缺日期必须失败：无到期日的台账会退化成永久信任
    return {"ok": not overdue and not missing, "overdue": overdue,
            "soon": soon, "fine": ok, "missing": missing}


def legacy_keys(govrule_repo: Path, trust_dir: Path) -> dict:
    """委派 govrule 盘点 legacy 钥：数量、到期后使用、剩余天数。"""
    py = _py(govrule_repo)
    runs = govrule_repo / "evidence" / "runs"
    receipts = govrule_repo / "evidence" / "receipts"
    cmd = [py, "-m", "govrule", "identity", "audit-legacy",
           "--trust", str(trust_dir),
           "--records-dir", str(runs), "--records-dir", str(receipts)]
    p = subprocess.run(cmd, cwd=str(govrule_repo), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    try:
        data = json.loads(p.stdout)
    except Exception:                                   # noqa: BLE001
        return {"ok": False, "reason": (p.stderr or p.stdout or "无输出")[:200]}
    return {"ok": p.returncode == 0, "exit": p.returncode, **data}


def freshness(repo: Path, max_age_days: int) -> tuple[bool, str]:
    """最近一次**成功** audit 是否在窗口内。停摆要单独报，不能混进失败。"""
    p = _log_path(repo)
    if not p.is_file():
        return False, "从未记录过 audit——无法判断是否停摆"
    last_ok = None
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            e = json.loads(line)
        except Exception:                               # noqa: BLE001
            continue
        if e.get("ok"):
            last_ok = e.get("at")
    if not last_ok:
        return False, "没有一次成功的 audit 记录"
    try:
        t = _dt.datetime.fromisoformat(last_ok)
    except Exception:                                   # noqa: BLE001
        return False, f"最后成功时间不可解析：{last_ok}"
    age = (_dt.datetime.now(_dt.timezone.utc) - t).total_seconds() / 86400
    if age > max_age_days:
        return False, f"最近一次成功 audit 已 {age:.0f} 天（> {max_age_days}）——停摆"
    return True, f"最近成功 {age:.1f} 天前"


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
    ap.add_argument("--legacy", action="store_true", help="同时盘点 legacy 钥")
    ap.add_argument("--record", action="store_true", help="把本次结果追加到 trust/audit-log.jsonl")
    ap.add_argument("--ca-review-days", type=int, default=0,
                    help="检查 CA 锚复审期：N 天内到期即提示，已过期记失败")
    ap.add_argument("--freshness-days", type=int, default=0,
                    help="检查停摆：最近一次成功 audit 超过 N 天即失败")
    args = ap.parse_args(argv)

    from .roots import DATA_ROOT
    # 9c0019f 把 root 推导收进 roots.py 时漏改了本函数的调用点，导致
    # --ca-review-days / --freshness-days / 默认审计全在 NameError 上崩。
    # 数据锚点只有 DATA_ROOT 一个，这里显式取名，避免再出现"凭空变量"。
    root = DATA_ROOT
    trust = (root / args.trust) if not Path(args.trust).is_absolute() else Path(args.trust)
    if not trust.exists():
        print(f"信任根不存在：{trust}", file=sys.stderr)
        return 2
    if args.ca_review_days:
        ca = ca_review(root, args.ca_review_days)
        if not ca["ok"]:
            print(f"CA-REVIEW FAIL {ca.get('reason', '')}".rstrip())
            for r in ca.get("overdue", []):
                print(f"  OVERDUE {r['file']} review_due={r['review_due']} days={r['days']}")
            for r in ca.get("missing", []):
                print(f"  MISSING {r['file']} {r['reason']}")
            return 1
        for r in ca.get("soon", []):
            print(f"CA-REVIEW DUE {r['file']} 还有 {r['days']} 天（{r['review_due']}）")
        print(f"CA-REVIEW OK {len(ca['fine'])} 份锚未临期")

    if args.freshness_days:
        ok, reason = freshness(root, args.freshness_days)
        print(("OK   " if ok else "STALE ") + reason)
        if not ok:
            return 1

    res = run(root.parent / "govrule", trust, args.limit)
    if args.legacy:
        lk = legacy_keys(root.parent / "govrule", trust)
        print(f"LEGACY  {lk.get('legacy', '?')} 把（到期后仍在用 "
              f"{lk.get('still_used_after_deadline', '?')}）")
        for k in lk.get("keys", []):
            print(f"  {k['fingerprint']} 用 {k['records']}/{k['records_scanned']} 条，"
                  f"剩 {k['days_left']} 天，到期后 {k['records_after_effective']}")
        if not lk.get("ok", False):
            return lk.get("exit", 1)
    if args.record:
        print(f"log: {record(root, res)}")
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        for t in res["targets"]:
            mark = "UNSIGNED" if t.get("unsigned") else ("OK  " if t["ok"] else "FAIL")
            print(f"{mark:<9} {t['kind']:<8} {t['file']:<34} {t['detail']}")
        print(f"== audit: {res['checked']} 项，失败 {len(res['failed'])}，"
              f"未签名 {len(res['unsigned'])}（未签名不等于被篡改，但不可验证）")
    return 0 if not res["failed"] else 1
