#!/usr/bin/env python3
"""提交后轻量发版提示（post-commit 钩子的实盘，非阻断）。

设计约束来自实测与调研（2026-12-09）：
  1. **不能阻断提交**。发版检查要联网查 PyPI，而「用钩子做必须联网的强校验，
     离线提交会被卡死」是 git 钩子的已知坑。所以挂在 **post-commit**（git 不允许它 abort），
     且任何异常都 exit 0。
  2. **只能在改了包源码时才出声**。每次提交都念一遍，人就会把钩子关掉——
     「误报一次的门禁会被关掉」。
  3. **不猜**。查不到 PyPI 就只说本地事实（版本 / tag / 子包），不编「应该没问题」。

判据与 release_doctor.py 同源但更轻：只查本仓、只查一次 HEAD 的改动。

用法（钩子会自动调；也可手动）：
    python ops/release_hint.py                 # 在仓根
    python ops/release_hint.py --repo <path>
    python ops/release_hint.py --quiet         # 静默：无事时完全不输出
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

#: 已上 PyPI 的仓 → 包名。不在表里的仓直接静默（钩子对非发布仓无意义）。
PYPI = {
    "agent": "siwpan-agent",
    "allin-governance": "allin-governance",
    "govrule": "govrule",
}


def sh(args: list[str], cwd: Path) -> str:
    try:
        r = subprocess.run(args, cwd=str(cwd), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=20)
        return r.stdout.strip()
    except Exception:                                    # noqa: BLE001
        return ""


def repo_root(start: Path) -> Path:
    out = sh(["git", "rev-parse", "--show-toplevel"], start)
    return Path(out) if out else start


def local_version(repo: Path) -> str:
    vf = repo / "VERSION"
    if vf.is_file():
        return vf.read_text(encoding="utf-8").strip().splitlines()[0]
    pj = repo / "pyproject.toml"
    if pj.is_file():
        text = pj.read_text(encoding="utf-8", errors="replace")
        m = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
        if m:
            return m.group(1)
        m = re.search(r'^version\s*=\s*\{\s*attr\s*=\s*"([^"]+)"', text, re.M)
        if m:
            p = repo / (m.group(1).rsplit(".", 1)[0].replace(".", "/") + ".py")
            if p.is_file():
                mm = re.search(r'^__version__\s*=\s*"([^"]+)"',
                               p.read_text(encoding="utf-8", errors="replace"), re.M)
                if mm:
                    return mm.group(1)
    return ""


def declared_packages(repo: Path) -> list[str]:
    pj = repo / "pyproject.toml"
    if not pj.is_file():
        return []
    text = pj.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^packages\s*=\s*\[(.*?)\]", text, re.M | re.S)
    return re.findall(r'"([^"]+)"', m.group(1)) if m else []


def head_files(repo: Path) -> list[str]:
    return [f for f in sh(["git", "show", "--name-only", "--pretty=format:", "HEAD"],
                          repo).splitlines() if f.strip()]


def tag_for(repo: Path, version: str) -> str:
    tags = set(sh(["git", "tag", "--sort=-v:refname"], repo).splitlines())
    for cand in (f"v{version}", version):
        if cand in tags:
            return cand
    return ""


def pypi_version(pkg: str, timeout: int = 8) -> str:
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{pkg}/json",
                                    timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))["info"]["version"]
    except Exception:                                    # noqa: BLE001
        return ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="提交后轻量发版提示")
    ap.add_argument("--repo", default=".", help="仓路径（默认当前目录）")
    ap.add_argument("--quiet", action="store_true", help="无事时不输出")
    args = ap.parse_args(argv)

    try:
        repo = repo_root(Path(args.repo).resolve())
        name = repo.name
        pkg = PYPI.get(name)
        if not pkg:
            return 0                                     # 非发布仓：静默

        pkgs = declared_packages(repo)
        if not pkgs:
            return 0

        # 只看「本次提交是否改了打包范围内的文件」——否则一句话都不说。
        pkg_dirs = [p.replace(".", "/") for p in pkgs]
        touched = [f for f in head_files(repo)
                   if f == "pyproject.toml" or any(f.startswith(d + "/") for d in pkg_dirs)]
        if not touched:
            return 0

        ver = local_version(repo)
        tag = tag_for(repo, ver) if ver else ""
        remote = pypi_version(pkg)

        lines = [f"[release-hint] 本次提交改了包源码：{touched[0]}"
                 + (f" 等 {len(touched)} 个" if len(touched) > 1 else "")]

        issues = []
        if not ver:
            issues.append("读不到本地版本（VERSION / pyproject / __version__ 都没有）")
        if ver and not remote:
            issues.append(f"PyPI 查不到（离线？）—— 本地版本 {ver}，无法比对")
        if ver and remote and ver != remote:
            issues.append(f"本地 {ver} ≠ PyPI {remote} —— 包源码改了但没发版")
        if ver and not tag:
            issues.append(f"缺 tag v{ver}（本地有版本号但无标记）")

        if issues:
            for i in issues:
                lines.append(f"  ! {i}")
            lines.append(f"  → 发版体检：python ops/release_doctor.py"
                         f"（包名 {pkg}）")
            print("\n".join(lines), file=sys.stderr)
        elif not args.quiet:
            print(f"[release-hint] 改动触及包源码，但版本一致（{ver} = PyPI，tag {tag}），无需发版",
                  file=sys.stderr)
    except Exception:                                    # noqa: BLE001
        return 0                                         # 钩子里永不因自身错误阻断
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
