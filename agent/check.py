"""`agent check` —— 一条命令看四仓是否真的被同一套判据管着。

为什么需要它：`govrule` 是判据的声明式表达，`allin` 的 20 道 Python 门禁是参照实现。
此前 govrule 只在 `agent verify` 里被调一次（只判契约），等于「装了没用」。
本命令把 govrule 变成**每次都能跑的例行判据**：

    agent check            # 四仓逐个跑 govrule，任一 fail 即 exit 1
    agent check --json     # 机读

口径（刻意保守）：
* **只看 verdict，不看 warn**。warn 是存量提示，不是阻断；
* govrule 不可用 ⇒ 如实 `unknown`，exit 2 —— 不假装通过；
* 规则路径取 `<发布区>/govrule/rules`，可用 `GOVRULE_RULES` 覆盖。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

MANAGED = ("agent", "allin", "allin-governance", "govrule")


def _rules_dir(repos: Path) -> Path:
    env = os.environ.get("GOVRULE_RULES")
    return Path(env) if env else repos / "govrule" / "rules"


def _govrule_version() -> str | None:
    try:
        proc = subprocess.run([sys.executable, "-m", "govrule", "--version"],
                              capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


def run(repos: Path, *, as_json: bool = False) -> int:
    rules = _rules_dir(repos)
    version = _govrule_version()
    rows: list[dict] = []
    if version is None:
        detail = "govrule 未安装（pip install govrule）"
        if as_json:
            print(json.dumps({"ok": False, "reason": detail}, ensure_ascii=False))
        else:
            print(f"[ENV] {detail}", file=sys.stderr)
        return 2
    if not rules.is_dir():
        detail = f"规则目录不存在：{rules}（用 GOVRULE_RULES 指定）"
        if as_json:
            print(json.dumps({"ok": False, "reason": detail}, ensure_ascii=False))
        else:
            print(f"[ENV] {detail}", file=sys.stderr)
        return 2

    for name in MANAGED:
        root = repos / name
        if not root.is_dir():
            rows.append({"repo": name, "verdict": "missing", "blocking": None})
            continue
        proc = subprocess.run(
            [sys.executable, "-m", "govrule", "run", "--rules", str(rules),
             "--root", str(root), "--quiet"],
            capture_output=True, text=True, timeout=900,
        )
        tail = [ln for ln in (proc.stdout or "").splitlines() if "|" in ln]
        last = tail[-1] if tail else ""
        blocking = None
        for token in last.split("|"):
            if "blocking" in token:
                try:
                    blocking = int(token.split()[-1])
                except (ValueError, IndexError):
                    pass
        verdict = {0: "pass", 1: "fail"}.get(proc.returncode, "unknown")
        rows.append({"repo": name, "verdict": verdict, "blocking": blocking,
                     "detail": last.strip()})

    failed = [r for r in rows if r["verdict"] != "pass"]
    if as_json:
        print(json.dumps({"ok": not failed, "govrule": version, "rules": str(rules),
                          "repos": rows}, ensure_ascii=False, indent=2))
    else:
        print(f"govrule {version}  规则 {rules}")
        print(f"{'仓':<18}{'verdict':<10}{'blocking':<10}证据")
        for r in rows:
            print(f"{r['repo']:<18}{r['verdict']:<10}{str(r['blocking'] or '-'):<10}"
                  f"{r.get('detail', '')[:60]}")
        if failed:
            print(f"\n{len(failed)} 个仓未通过；先跑 `agent check --json` 看证据行。")
    return 0 if not failed else 1


def main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="agent check", description="四仓例行判据（govrule）")
    ap.add_argument("--repos", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    return run(Path(args.repos), as_json=args.json)
