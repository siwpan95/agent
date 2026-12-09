"""把 9 仓新生成的 cli.py 各自提交并推送（一次性驱动）。

纪律：
* **只 add `cli.py`** —— 各仓工作树里可能有别人的未跟踪产物（如 shushan 的 docx），
  一起提交等于替人做了决定。
* 每仓独立，失败继续并记录，最后汇总（不因一个仓失败而中断其余 8 个）。
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

REPOS = Path(os.environ.get("AGENT_REPOS_ROOT", Path(__file__).resolve().parents[2]))
REPOS_LIST = [
    ("ai-dacao-archive", "master"),
    ("ai-dacao-dnd", "master"),
    ("ai-dacao-shushan", "master"),
    ("allin-PKM", "master"),
    ("dict-scene-engine", "python"),
    ("docx-converter", "main"),
    ("four-repo-env", "master"),
    ("particlefx", "master"),
    ("worldwright", "master"),
]

MSG = """chore(cli): 补统一 CLI 入口（info / version / selfcheck / launch）

由 allin 仓 tools/publish_area_cli.py 生成，只暴露能从本仓自身事实推导的能力，
不臆造业务子命令。生成后已实跑 `python cli.py info` 验证可出 JSON。

Machine: SIWPAN"""


def run(cmd, cwd):
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def main() -> int:
    rows = []
    for name, branch in REPOS_LIST:
        repo = REPOS / name
        if not (repo / "cli.py").is_file():
            rows.append((name, "无 cli.py", ""))
            continue
        run(["git", "add", "cli.py"], repo)
        c = run(["git", "commit", "-m", MSG], repo)
        if c.returncode != 0:
            tail = (c.stdout + c.stderr).strip().splitlines()
            rows.append((name, "commit 失败", tail[-1][:70] if tail else ""))
            continue
        p = run(["git", "push", "origin", branch], repo)
        if p.returncode != 0:
            tail = (p.stdout + p.stderr).strip().splitlines()
            rows.append((name, "push 失败", tail[-1][:70] if tail else ""))
            continue
        sha = run(["git", "rev-parse", "--short", "HEAD"], repo).stdout.strip()
        rows.append((name, "OK", sha))

    print(f"{'仓':<20}{'结果':<12}{'提交/原因'}")
    for name, status, detail in rows:
        print(f"{name:<20}{status:<12}{detail}")
    ok = sum(1 for _, s, _ in rows if s == "OK")
    print(f"\n{ok}/{len(REPOS_LIST)} 仓已提交并推送")
    return 0 if ok == len(REPOS_LIST) else 1


if __name__ == "__main__":
    raise SystemExit(main())
