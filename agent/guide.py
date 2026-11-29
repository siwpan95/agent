"""新人指南：源 → HTML 产物 → 可执行校验。

## 为什么指南要“生成”而不是手写 HTML

两条硬要求，手写无法同时满足：

1. **版本不能写死**。指南里要出现 `allin-governance 2.5.19` 这类字样（读者的预期输出），
   手写就必然漂移——旧指南把 `2.5.1` 写死在正文里，现网早就是 2.5.x 了。
   现在版本从各仓 `pyproject.toml` 读，写进产物时是**当下真值**。
2. **命令必须真的能跑**。指南里的每一条命令都带 `data-run`，`agent guide run` 会逐条执行
   并核对 `data-expect`。写得再漂亮也只能延缓腐坏，**被执行**才是唯一的保鲜手段。

## 为什么不引入 Markdown 渲染器

`agent` 零依赖是硬约束（否则新人第一步就要装东西）。自己写 md→html 只能覆盖子集，
而指南又需要 `<details>`（折叠原理）、`<kbd>`、侧边目录这类结构。所以：

- 源是 HTML 片段（`*.html.in`），只比产物多几个 `{{VERSION_*}}` 占位符；
- 生成 = 替换占位符 + 校验链接。**没有模板语言，没有构建系统**。

产物与源都入库：读者 clone 下来双击就能看，不需要先装 Python。

## 三个子命令

- `build`：渲染 `*.html.in` → `*.html`；
- `check`：不写盘，重算后与盘上比对（占位符是否残留、产物是否过期、内部链接是否断）；
- `run`：执行指南里 `data-run` 的命令。默认跳慢命令，`--full` 全跑。

产物里**不写生成时间**：时间戳会让 `check` 永远判脏，那是最容易养成的假红。
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

GUIDE_DIR = Path(__file__).resolve().parents[1] / "docs" / "guide"
SOURCES = ("index.html.in", "use.html.in", "dev.html.in")
PLACEHOLDER = re.compile(r"\{\{([A-Z_]+)\}\}")
HREF = re.compile(r'href="([^"]+)"')


def _version(repo: Path) -> str:
    """仓的当前版本：pyproject 静态 → `<pkg>/_version.py` → `VERSION` 文件。

    三条路径都试，是因为四仓不统一：agent 静态写 pyproject，govrule 用
    `dynamic` + `_version.py` 单一事实源，governance 用 `VERSION` 文件。
    读不到给 `unknown`——**不猜**，猜出来的版本会教错人。
    """
    try:
        data = tomllib.loads((repo / "pyproject.toml").read_text(encoding="utf-8"))
        static = (data.get("project") or {}).get("version")
        if static:
            return str(static)
    except (OSError, tomllib.TOMLDecodeError):
        pass
    for cand in sorted(repo.glob("*/_version.py")):
        m = re.search(r'^__version__\s*=\s*"([^"]+)"', cand.read_text(encoding="utf-8"), re.M)
        if m:
            return m.group(1)
    version_file = repo / "VERSION"
    if version_file.is_file():
        return version_file.read_text(encoding="utf-8").strip().splitlines()[0]
    return "unknown"


def versions(repos: Path) -> dict[str, str]:
    names = {"VERSION_AGENT": "agent", "VERSION_GOVERNANCE": "allin-governance",
             "VERSION_GOVRULE": "govrule"}
    return {key: _version(repos / repo) for key, repo in names.items()}


def render(source: Path, subs: dict[str, str]) -> str:
    text = source.read_text(encoding="utf-8")
    missing = sorted({m.group(1) for m in PLACEHOLDER.finditer(text)} - set(subs))
    if missing:
        raise SystemExit(f"{source.name}: 未知占位符 {', '.join(missing)}")
    for key, value in subs.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def build(repos: Path, *, check: bool = False) -> int:
    subs = versions(repos)
    rows: list[tuple[str, str]] = []
    bad = 0
    for name in SOURCES:
        src = GUIDE_DIR / name
        if not src.is_file():
            print(f"[MISS] 源文件不存在：{src}", file=sys.stderr)
            return 2
        want = render(src, subs)
        out = src.with_suffix("")            # use.html.in -> use.html
        if check:
            got = out.read_text(encoding="utf-8") if out.is_file() else None
            if got is None:
                rows.append((name, "缺产物（跑 agent guide build）"))
                bad += 1
            elif got != want:
                rows.append((name, "过期（源已改，产物未重建）"))
                bad += 1
            else:
                rows.append((name, "ok"))
        else:
            out.write_text(want, encoding="utf-8", newline="\n")
            rows.append((name, f"写出 {out.name}"))

    # 内部链接：只查相对路径，外链与锚点不管。断链在新人眼里就是「文档坏了」。
    for name in SOURCES:
        out = (GUIDE_DIR / name).with_suffix("")
        if not out.is_file():
            continue
        for href in HREF.findall(out.read_text(encoding="utf-8")):
            if href.startswith(("http://", "https://", "#", "mailto:")) or "{{" in href:
                continue
            target = (out.parent / href.split("#", 1)[0]).resolve()
            if not target.exists():
                rows.append((name, f"断链 → {href}"))
                bad += 1

    for name, detail in rows:
        mark = "ok  " if detail in ("ok",) or detail.startswith("写出") else "FAIL"
        print(f"{mark} {name:<16}{detail}")
    if check:
        print(f"== guide check: {'clean' if not bad else f'{bad} 项待处理'}")
    return 0 if not bad else 1


def _blocks(doc: Path) -> list[dict]:
    """取出 `data-run` 的代码块：命令、期望子串、cwd、是否慢、作用域。"""
    text = doc.read_text(encoding="utf-8")
    out = []
    for m in re.finditer(r'<pre[^>]*data-run="([^"]+)"[^>]*>(.*?)</pre>', text, re.S):
        attrs, body = m.group(1), m.group(2)
        tag = m.group(0)
        expect = re.search(r'data-expect="([^"]*)"', tag)
        cwd = re.search(r'data-cwd="([^"]*)"', tag)
        cmds = [html.unescape(line).strip() for line in re.sub(r"<[^>]+>", "", body).splitlines()]
        out.append({
            "scope": attrs,                      # repo | cleanroom
            "cmds": [c for c in cmds if c],
            "expect": html.unescape(expect.group(1)) if expect else "",
            "cwd": cwd.group(1) if cwd else "",
            "slow": 'data-slow="1"' in tag,
        })
    return out


def _py(where: Path) -> str:
    """命令里的 `{py}`：优先该仓自己的 venv，其次当前解释器。

    指南写 `{py} -m govrule` 而不是写死 `.venv/Scripts/python.exe`——后者在 macOS/Linux
    上是 `bin/python`，写死就等于把指南锁在 Windows 上。
    """
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python"):
        cand = where / rel
        if cand.is_file():
            return f'"{cand}"'
    return f'"{sys.executable}"'


def run(repos: Path, *, full: bool = False, scope: str = "repo") -> int:
    doc = GUIDE_DIR / ("use.html" if scope == "cleanroom" else "dev.html")
    blocks = [b for b in _blocks(doc) if b["scope"] == scope]
    if not blocks:
        print(f"{doc.name} 里没有 data-run={scope} 的块", file=sys.stderr)
        return 2
    ran = skipped = 0
    for block in blocks:
        if block["slow"] and not full:
            print(f"  [skip] {' && '.join(block['cmds'])}（慢命令，--full 才跑）")
            skipped += 1
            continue
        where = repos / block["cwd"] if block["cwd"] else repos
        for cmd in block["cmds"]:
            cmd = cmd.replace("{py}", _py(where))
            proc = subprocess.run(cmd, shell=True, cwd=str(where), capture_output=True,
                                  text=True, encoding="utf-8", errors="replace",
                                  env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            out = (proc.stdout or "") + (proc.stderr or "")
            if proc.returncode != 0 or (block["expect"] and block["expect"] not in out):
                print(f"FAIL {cmd}")
                print(f"  exit={proc.returncode}  cwd={where}")
                for line in out.splitlines()[:15]:
                    print("  " + line)
                if block["expect"] and block["expect"] not in out:
                    print(f"  期望输出含：{block['expect']!r}")
                return 1
            ran += 1
            print(f"  ok   {cmd}")
    print(f"== guide run: 执行 {ran} 条，跳过 {skipped} 条")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent guide", description="新人指南：构建 / 校验 / 跑命令")
    ap.add_argument("action", choices=["build", "check", "run", "versions"], nargs="?", default="check")
    ap.add_argument("--repos", default=str(Path(__file__).resolve().parents[2]))
    ap.add_argument("--full", action="store_true", help="run 时包含慢命令")
    ap.add_argument("--scope", choices=["repo", "cleanroom"], default="repo",
                    help="run 时读哪一册：repo=开发册（四仓），cleanroom=使用册（临时仓）")
    args = ap.parse_args(argv)
    repos = Path(args.repos)

    if args.action == "versions":
        print(json.dumps(versions(repos), ensure_ascii=False, indent=2))
        return 0
    if args.action == "build":
        return build(repos)
    if args.action == "check":
        return build(repos, check=True)
    return run(repos, full=args.full, scope=args.scope)
