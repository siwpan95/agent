"""总入口的「一屏」：不带参数时该看到什么。

这不是花架子：`agent` 打出来就该知道自己在哪、下一步做什么，而不是丢一段 usage。
判据仍由 `agent check` 出（govrule），这里只汇总**别名与状态**，不重复判定。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

MANAGED = ("agent", "allin", "allin-governance", "govrule")


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                          text=True).stdout.strip()


def _orders_line(repos: Path) -> str:
    """交付链一行：几单、最新一单到哪一步。

    不在这里重算 gaps（那是 `agent status` 的口径，重算就会出现两套判定）。
    """
    cwd = repos / "govrule"
    if not (cwd / "evidence").is_dir():
        return "交付链：govrule 未初始化（无 evidence/）"
    try:
        proc = subprocess.run([sys.executable, "-m", "govrule", "order", "list", "--json"],
                              cwd=str(cwd), capture_output=True, text=True, timeout=60)
        rows = json.loads(proc.stdout or "[]")
    except (OSError, subprocess.SubprocessError, ValueError):
        return "交付链：读取失败（govrule order list --json）"
    if not rows:
        return "交付链：**0 单**（发版前先 `govrule order open`）"
    rows.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    last = rows[0]
    tail = "" if last.get("state") in ("delivered", "closed") else "　← 未交付，见 `agent status`"
    return (f"交付链：{len(rows)} 单，最新 `{last.get('order_id')}` "
            f"{last.get('state')}（{last.get('title', '')[:28]}）{tail}")


def render(repos: Path) -> str:
    lines = ["agent —— 总入口（控制面：不持有事实、不写被治理仓）", ""]
    lines.append(f"{'仓':<18}{'HEAD':<10}{'工作树':<10}{'ahead'}")
    for name in MANAGED:
        root = repos / name
        if not (root / ".git").is_dir():
            lines.append(f"{name:<18}{'-':<10}{'缺失':<10}-")
            continue
        dirty = "脏" if _git(root, "status", "--porcelain") else "clean"
        ahead = _git(root, "rev-list", "--count", "@{u}..HEAD") or "-"
        lines.append(f"{name:<18}{_git(root, 'rev-parse', '--short', 'HEAD'):<10}{dirty:<10}{ahead}")

    from . import wiring
    data = wiring.check(repos)
    edges = data.get("edges", [])
    # `kinds` 按边的**类型**计数，不是按状态；状态要自己数。
    ok_n = sum(1 for e in edges if e["status"] == "ok")
    gap_n = sum(1 for e in edges if e["status"] == "gap")
    fails = [e for e in edges if e["status"] == "fail"]
    direction = (data.get("direction") or {}).get("ok")
    lines.append("")
    lines.append(f"接线：{'pass' if data.get('ok') else 'FAIL'}"
                 f"（{len(edges)} 边 · ok {ok_n} / gap {gap_n} / fail {len(fails)}）"
                 f"　方向判据：{'通过' if direction else '违反'}")
    lines.append("")
    lines.append(_orders_line(repos))
    lines.append(_ledger_line(repos))
    lines.append("")
    lines.append("判据（govrule，版本钉在 allin/requirements-dev.txt）：")
    lines.append("  agent check            四仓逐个判，任一 fail 即 exit 1")
    lines.append("  agent check --json     机读")
    lines.append("")
    lines.append("其余：verify 契约 · wiring 接线 · status 订单链 · kb 知识索引 · capabilities 能力目录")
    return "\n".join(lines)


def _ledger_line(repos: Path) -> str:
    """本机月账一行：落后几天、缺几天。

    这一行是「习惯」的替代品：不会有人每天记得查月账，所以让入口每次都提。
    只读，不落账；落账是 `agent ledger tick` 的事。
    """
    try:
        from .ledger import status as ledger_status
        st = ledger_status(repos)
    except Exception as exc:                        # noqa: BLE001
        return f"月账：读取失败（{type(exc).__name__}: {str(exc)[:60]}）"
    if st["ok"]:
        return (f"月账：{st['month']} 已入账 {st['covered_days']}/{st['evidence_days']} 天"
                f"（最新 {st['latest'] or '-'}）")
    tail = f"，最新 {st['latest']}" if st["latest"] else ""
    return (f"月账：{st['month']} 已入账 {st['covered_days']}/{st['evidence_days']} 天，"
            f"**缺 {len(st['unbooked'])} 天**{tail}　← `agent ledger tick`")


def main(repos: Path) -> int:
    print(render(repos))
    return 0
