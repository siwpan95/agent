"""`agent flow` —— allin 全流程巡检的入口转发。

为什么不重写：allin 的 `tools/auto_flow.py` 已经是定时任务打磨过的实现
（sync → gates → preflight → status，绝不 push），并且自带结构化汇总行
`ALLIN_AUTO_FLOW_SUMMARY` 供无人值守判定。agent 只做两件事：
**换到正确的工作目录**、**把汇总行挑出来**。重写一遍就是两份实现。

口径：退出码原样透传；没有汇总行 ⇒ 判据缺失，按 exit 3 报（不假装通过）。
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SUMMARY = "ALLIN_AUTO_FLOW_SUMMARY"


def run(repos: Path, *, quick: bool = False, no_fetch: bool = False,
        with_platform: bool = False, as_json: bool = False) -> int:
    script = repos / "allin" / "tools" / "auto_flow.py"
    if not script.is_file():
        print(f"[ENV] 找不到全流程脚本：{script}", file=sys.stderr)
        return 2
    argv = [sys.executable, str(script)]
    if quick:
        argv.append("--quick")
    if no_fetch:
        argv.append("--no-fetch")
    if with_platform:
        argv.append("--with-platform")
    if as_json:
        argv.append("--json")
    try:
        proc = subprocess.run(argv, cwd=str(repos / "allin"), capture_output=True,
                              text=True, timeout=1800)
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[ENV] 全流程启动失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    out = (proc.stdout or "").rstrip()
    if out:
        print(out)
    if proc.stderr:
        print(proc.stderr.rstrip(), file=sys.stderr)
    # 汇总行是无人值守的唯一判据；缺了就是判据缺失，不能因为 exit 0 就当通过。
    if not any(line.startswith(SUMMARY) for line in out.splitlines()):
        print(f"[ENV] 未产出 {SUMMARY} 汇总行 —— 判据缺失，按失败处理", file=sys.stderr)
        return 3
    return proc.returncode


def main(repos: Path, argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="agent flow", description="allin 全流程巡检（转发 auto_flow）")
    ap.add_argument("--quick", action="store_true", help="只做同步核对 + 状态汇总")
    ap.add_argument("--no-fetch", action="store_true", help="跳过 git fetch（离线）")
    ap.add_argument("--with-platform", action="store_true", help="门禁额外跑 platform check/test/harness")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    return run(repos, quick=args.quick, no_fetch=args.no_fetch,
               with_platform=args.with_platform, as_json=args.json)
