#!/usr/bin/env python3
"""发版体检：三个上 PyPI 的仓，有没有「改了没发 / 发了是坏包 / 版本对不上」。

为什么需要它（2026-12-09 两次实测）：
  1. agent 1.4.0 发了，但 wheel 漏了 `agent.expertise` 子包 —— 装出来
     `agent expertise check` 直接 ImportError。本机测试全绿，因为跑的是源码。
  2. allin-governance 的 ports 功能（cd8c52b，+189 行）在 v2.6.0 tag 之后提交，
     版本号没动 ⇒ PyPI 上的 2.6.0 不含该功能，`ports` 子命令根本不存在。

共同点：**本地全绿 ≠ 发出去的包是对的**。所以检查必须比对三样东西：
  盘上代码（HEAD）、版本声明、PyPI 上的实际包。

检查项（逐仓）：
  A 版本一致性：pyproject / 版本文件 / PyPI 最新版
  B 未发版改动：版本 tag 之后是否还有改过包源码的提交
  C 包完整性：pyproject 的 packages 是否覆盖所有含 __init__.py 的目录
  D tag 缺失：PyPI 有该版本但本地无对应 tag（可追溯性）

用法：
  python ops/release_doctor.py                # 人读
  python ops/release_doctor.py --json         # 机读
  python ops/release_doctor.py --offline      # 不联网（只查本地声明与 tag）

退出码：0 全部健康；1 有需处理的项；3 网络不可用且未加 --offline。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPOS = Path(os.environ.get("AGENT_REPOS_ROOT", ROOT.parent))

#: 已上 PyPI 的仓 → PyPI 包名
PYPI_REPOS = {
    "agent": "siwpan-agent",
    "allin-governance": "allin-governance",
    "govrule": "govrule",
}


def sh(cmd: list[str], cwd: Path) -> str:
    try:
        r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=30)
        return r.stdout.strip()
    except Exception:                                    # noqa: BLE001
        return ""


def local_version(repo: Path) -> tuple[str, str]:
    """返回 (版本, 来源)。优先 VERSION 文件，其次 pyproject 静态 version。"""
    vf = repo / "VERSION"
    if vf.is_file():
        return vf.read_text(encoding="utf-8").strip().splitlines()[0], "VERSION"
    pj = repo / "pyproject.toml"
    if pj.is_file():
        text = pj.read_text(encoding="utf-8", errors="replace")
        m = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
        if m:
            return m.group(1), "pyproject"
        m = re.search(r'^version\s*=\s*\{\s*attr\s*=\s*"([^"]+)"', text, re.M)
        if m:
            # 动态版本：去模块里读 __version__
            mod = m.group(1).rsplit(".", 1)[0].replace(".", "/") + ".py"
            p = repo / mod
            if p.is_file():
                mm = re.search(r'^__version__\s*=\s*"([^"]+)"',
                               p.read_text(encoding="utf-8", errors="replace"), re.M)
                if mm:
                    return mm.group(1), mod
    return "", "未找到"


def declared_packages(repo: Path) -> list[str]:
    pj = repo / "pyproject.toml"
    if not pj.is_file():
        return []
    text = pj.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^packages\s*=\s*\[(.*?)\]", text, re.M | re.S)
    if not m:
        return []
    return re.findall(r'"([^"]+)"', m.group(1))


def actual_packages(repo: Path, pkg_root: str) -> list[str]:
    base = repo / pkg_root
    out = []
    for init in base.glob("**/__init__.py"):
        rel = init.parent.relative_to(repo)
        out.append(".".join(rel.parts))
    return sorted(out)


def pypi_version(pkg: str) -> str | None:
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{pkg}/json", timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))["info"]["version"]
    except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError):
        return None


def tag_for(repo: Path, version: str) -> str | None:
    tags = sh(["git", "tag", "--sort=-v:refname"], repo).splitlines()
    for cand in (f"v{version}", version):
        if cand in tags:
            return cand
    return None


def commits_after_tag(repo: Path, tag: str, pkg_dirs: list[str]) -> list[str]:
    """tag 之后**改了打包范围内文件**的提交。

    为什么不能只数提交数：改文档、改 ops/ 脚本、改 capabilities.yml 都不进 wheel，
    天天都会有提交。**误报一次的门禁会被关掉**（govrule 自己的原话），
    所以只认真正影响包内容的路径：packages 声明目录下的文件 + pyproject.toml。
    """
    if not pkg_dirs:
        out = sh(["git", "log", "--oneline", f"{tag}..HEAD"], repo)
        return [ln for ln in out.splitlines() if ln.strip()]

    # 逐提交查询改了哪些文件。
    #
    # 为什么不用一次性的 `--format=... --name-only`：那个输出里 header 行带 `\t\n`
    # 再接一个空行，按 "\n\n" 切块时**文件名会被切到下一块**，于是 files 恒为空、
    # 全仓永远不报「改了包源码没发版」（2026-12-09 实测漏报 govrule/kb.py 那次）。
    # 判据漏报比不报更糟，所以改成逐个提交查，提交数不多，代价可接受。
    commits = [c for c in sh(["git", "log", "--format=%h", f"{tag}..HEAD"], repo).splitlines()
               if c.strip()]
    hits: list[str] = []
    for c in commits:
        subject = sh(["git", "log", "-1", "--format=%s", c], repo)
        files = sh(["git", "show", "--name-only", "--pretty=format:", c], repo).splitlines()
        relative = [f for f in files
                    if f == "pyproject.toml"
                    or any(f.startswith(d.replace(".", "/") + "/") for d in pkg_dirs)]
        if relative:
            hits.append(f"{c} {subject[:70]} ({len(relative)} 个包内文件)")
    return hits


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="三仓发版体检")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--offline", action="store_true", help="不查 PyPI")
    args = ap.parse_args(argv)

    report = []
    problems = 0
    net_failed = False

    for name, pkg in PYPI_REPOS.items():
        repo = REPOS / name
        row: dict = {"repo": name, "pypi_pkg": pkg, "issues": []}
        if not repo.is_dir():
            row["issues"].append(f"仓不存在：{repo}")
            report.append(row)
            problems += len(row["issues"])
            continue

        ver, src = local_version(repo)
        row["local_version"] = ver
        row["version_source"] = src

        remote = None if args.offline else pypi_version(pkg)
        if not args.offline and remote is None:
            net_failed = True
        row["pypi_version"] = remote
        if remote and ver and remote != ver:
            row["issues"].append(f"版本不一致：本地 {ver} / PyPI {remote}")

        pkgs = declared_packages(repo)
        tag = tag_for(repo, ver)
        row["tag"] = tag
        if ver and not tag:
            row["issues"].append(f"缺 tag v{ver}（PyPI 上有该版本但本地无标记）")
        if tag:
            later = commits_after_tag(repo, tag, pkgs)
            row["commits_after_tag"] = len(later)
            if later:
                row["issues"].append(
                    f"tag {tag} 之后还有 {len(later)} 个提交（若有包源码改动则需再发版）："
                    + later[0][:60])

        if pkgs:
            root_pkg = pkgs[0]
            actual = actual_packages(repo, root_pkg)
            missing = [p for p in actual if p not in pkgs]
            row["packages_declared"] = len(pkgs)
            row["packages_actual"] = len(actual)
            if missing:
                row["issues"].append(f"packages 漏子包：{missing}（wheel 会缺它们）")

        problems += len(row["issues"])
        report.append(row)

    if args.json:
        print(json.dumps({"repos": report, "problems": problems}, ensure_ascii=False, indent=2))
    else:
        for row in report:
            head = f"{row['repo']:<18} 本地 {row.get('local_version') or '?':<8}"
            head += f" PyPI {row.get('pypi_version') or '—':<8} tag {row.get('tag') or '—'}"
            print(head)
            for issue in row["issues"]:
                print(f"    ! {issue}")
        print()
        if problems == 0:
            print("发版体检：三仓健康（版本一致 / 有 tag / 无漏子包 / tag 后无待发提交）")
        else:
            print(f"发版体检：{problems} 项待处理")

    if net_failed and problems == 0:
        print("（PyPI 查询失败，仅本地结论可信；网络恢复后重跑）", file=sys.stderr)
        return 3
    return 0 if problems == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
