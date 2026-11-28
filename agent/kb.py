"""总入口的知识检索：委派 govrule kb，把结果直接作为上下文返回。

入口不实现检索（谁对格式负责谁提供命令），只负责「把问题变成一次 kb search」。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _py(repo: Path) -> str:
    exe = repo / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return str(exe) if exe.is_file() else sys.executable


def query(govrule_repo: Path, q: str, budget: int = 4000) -> tuple[int, str]:
    p = subprocess.run([_py(govrule_repo), "-m", "govrule", "kb", "search",
                        "--root", str(govrule_repo), "--query", q,
                        "--budget", str(budget)],
                       cwd=str(govrule_repo), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="kb", description="查知识库（委派 govrule kb search）")
    ap.add_argument("--query", required=True)
    ap.add_argument("--budget", type=int, default=4000)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = Path(__file__).resolve().parent.parent
    rc, out = query(root.parent / "govrule", args.query, args.budget)
    print(out)
    return rc
