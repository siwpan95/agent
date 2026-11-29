"""`agent hosts` —— 四仓在 gitee / GitHub / PyPI 上的真实位置。

为什么需要它
------------
「仓同步了吗」此前只能靠人记：`git remote -v` 看不出 **origin 推去哪**（allin 的
origin 有两个 pushurl，另外三仓只有一个），而 `ls-remote` 又要逐仓手敲。
两件事因此长期不可见：

* 某个仓的 `git push origin` **只落到 gitee**，GitHub 侧静默落后；
* 某个包在 PyPI 上的版本与仓里的 `VERSION` 早已分叉。

本命令只读，不推送。它给的是「推之前该知道的事实」，以及一条拓扑判据。

口径
----
* 远端按 **配置里的 pushurl** 判，不按名字：名字叫 origin 不等于推去 origin 的 url；
* `ahead/behind` 用 `merge-base --is-ancestor`，分 `same / ahead / behind / diverged`；
* 拿不到远端（私有仓无凭据、网络失败）⇒ `unknown`，**不当作同步**；
* 拓扑判据：`origin` 的 pushurl 必须同时含 gitee 与 github 两个宿主，
  缺一个就报「镜像缺口」——这正是 govrule 长期没有 GitHub 的形态。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

MANAGED = ("agent", "allin", "allin-governance", "govrule")

#: 仓 → PyPI 包名（没有发布就不列）。
PACKAGES = {"allin-governance": "allin-governance", "govrule": "govrule"}

HOSTS = ("gitee.com", "github.com")


def _git(root: Path, *args: str, timeout: int = 60) -> tuple[int, str]:
    try:
        proc = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return proc.returncode, (proc.stdout or "").strip()


def push_urls(root: Path) -> list[str]:
    """origin 的推送目标（可能多个）。没有 pushurl 时回落到 url。"""
    code, out = _git(root, "config", "--get-all", "remote.origin.pushurl")
    if code == 0 and out:
        return [line.strip() for line in out.splitlines() if line.strip()]
    code, out = _git(root, "config", "--get", "remote.origin.url")
    return [out.strip()] if code == 0 and out else []


def host_of(url: str) -> str:
    # 先认 `user@host`（scp 形态 `git@github.com:o/r.git` 与 `ssh://git@host/…` 都命中），
    # 再退回 `//host`。反过来会把 `ssh://git@host` 截成 `git@host`。
    m = re.search(r"@([^/:]+)", url) or re.search(r"//([^/:]+)", url)
    return (m.group(1).lower() if m else "").removeprefix("www.")


def remote_head(url: str) -> str:
    """远端 HEAD 的 SHA；拿不到就返回空串（unknown，不当同步）。"""
    try:
        proc = subprocess.run(["git", "ls-remote", "--", url, "HEAD"],
                              capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ""
    if proc.returncode != 0:
        return ""
    line = (proc.stdout or "").strip().splitlines()
    return line[0].split()[0] if line else ""


def relation(root: Path, local: str, remote: str) -> str:
    if not remote:
        return "unknown"
    if remote == local:
        return "same"
    code, _ = _git(root, "merge-base", "--is-ancestor", remote, local)
    if code == 0:
        return "ahead"
    code, _ = _git(root, "merge-base", "--is-ancestor", local, remote)
    if code == 0:
        return "behind"
    return "diverged"


def local_version(root: Path) -> str:
    version_file = root / "VERSION"
    if version_file.is_file():
        return version_file.read_text(encoding="utf-8").strip()
    init = root / "src" / "allin_governance" / "__init__.py"
    if init.is_file():
        m = re.search(r"__version__\s*=\s*\"([^\"]+)\"", init.read_text(encoding="utf-8"))
        if m:
            return m.group(1)
    mod = root / "govrule" / "_version.py"
    if mod.is_file():
        m = re.search(r"__version__\s*=\s*\"([^\"]+)\"", mod.read_text(encoding="utf-8"))
        if m:
            return m.group(1)
    return ""


def pypi_version(pkg: str) -> str:
    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{pkg}/json", timeout=15) as fh:
            return json.loads(fh.read().decode())["info"]["version"]
    except Exception:                                    # noqa: BLE001
        return ""


def collect(repos: Path) -> dict:
    rows = []
    for name in MANAGED:
        root = repos / name
        if not (root / ".git").is_dir():
            rows.append({"repo": name, "present": False})
            continue
        code, local = _git(root, "rev-parse", "HEAD")
        _, branch = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
        urls = push_urls(root)
        targets = []
        seen = set()
        for url in urls:
            host = host_of(url)
            if not host or host in seen:
                continue
            seen.add(host)
            sha = remote_head(url)
            targets.append({"host": host, "url": url, "head": sha,
                            "relation": relation(root, local, sha)})
        pkg = PACKAGES.get(name)
        row = {"repo": name, "present": True, "branch": branch, "local": local,
               "targets": targets,
               "topology": sorted(set(HOSTS) - seen),
               "pypi": pypi_version(pkg) if pkg else "",
               "local_version": local_version(root) if pkg else ""}
        rows.append(row)
    return {"repos": rows}


def main(repos: Path, argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="agent hosts", description="四仓在 gitee/GitHub/PyPI 的位置")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    data = collect(repos)

    bad = 0
    for row in data["repos"]:
        if not row.get("present"):
            bad += 1
            continue
        for target in row["targets"]:
            if target["relation"] != "same":
                bad += 1
        if row["topology"]:
            bad += 1
        if row["pypi"] and row["local_version"] and row["pypi"] != row["local_version"]:
            bad += 1

    if args.json:
        data["ok"] = bad == 0
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0 if bad == 0 else 1

    print(f"{'仓':<18}{'本地':<9}{'分支':<8}远端")
    for row in data["repos"]:
        if not row.get("present"):
            print(f"{row['repo']:<18}{'-':<9}{'-':<8}缺失")
            continue
        cells = " ".join(f"{t['host'].split('.')[0]}={t['head'][:7] or 'unknown'}"
                         f"({t['relation']})" for t in row["targets"]) or "无推送目标"
        print(f"{row['repo']:<18}{row['local'][:7]:<9}{row['branch']:<8}{cells}")

    print()
    for row in data["repos"]:
        if not row.get("present"):
            continue
        if row["topology"]:
            print(f"[拓扑缺口] {row['repo']:<18}origin 未推到：{'、'.join(row['topology'])}"
                  f"（`git push origin` 不会更新它）")
        if row["pypi"]:
            mark = "" if row["pypi"] == row["local_version"] else "  ← 与仓内版本不一致"
            print(f"[PyPI]     {row['repo']:<18}{row['pypi']}（仓内 {row['local_version']}）{mark}")
    if bad:
        print(f"\n{bad} 处待处理。推送属高风险动作：先用本表确认「推哪里、推完会变成什么」，再动。")
    else:
        print("\n四仓在 gitee / GitHub / PyPI 三侧一致。")
    return 0 if bad == 0 else 1
