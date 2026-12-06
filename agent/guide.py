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
import time
import sys
import tomllib
from pathlib import Path

from .roots import DATA_ROOT, REPOS

GUIDE_DIR = DATA_ROOT / "docs" / "guide"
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


#: 产物里的版本落点（与 use.html.in 的「预期输出」一一对应）。
#: CI 只 checkout 本仓，读不到同级仓——这些正则把已入库产物里的版本反解出来，
#: 用作 check 的 substitution。这样「产物是否由源生成」与「四仓是否并排」解耦：
#: 前者是文档完整性（每次 push 都该验），后者是发版拓扑（本地才齐全）。
_VERSION_IN_OUTPUT = {
    "VERSION_AGENT": re.compile(r"agent (\d+\.\d+\.\d+)"),
    "VERSION_GOVERNANCE": re.compile(r"allin-governance (\d+\.\d+\.\d+)"),
    "VERSION_GOVRULE": re.compile(r"govrule (\d+\.\d+\.\d+)"),
}


def versions(repos: Path, *, from_output: bool = False) -> dict[str, str]:
    names = {"VERSION_AGENT": "agent", "VERSION_GOVERNANCE": "allin-governance",
             "VERSION_GOVRULE": "govrule"}
    subs = {key: _version(repos / repo) for key, repo in names.items()}
    if from_output:
        corpus = ""
        for name in SOURCES:
            out = (GUIDE_DIR / name).with_suffix("")
            if out.is_file():
                corpus += out.read_text(encoding="utf-8") + "\n"
        for key, pattern in _VERSION_IN_OUTPUT.items():
            if subs[key] == "unknown":
                found = pattern.search(corpus)
                if found:
                    subs[key] = found.group(1)
    return subs


def render(source: Path, subs: dict[str, str]) -> str:
    text = source.read_text(encoding="utf-8")
    missing = sorted({m.group(1) for m in PLACEHOLDER.finditer(text)} - set(subs))
    if missing:
        raise SystemExit(f"{source.name}: 未知占位符 {', '.join(missing)}")
    for key, value in subs.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def build(repos: Path, *, check: bool = False) -> int:
    subs = versions(repos, from_output=check)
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
        rc = re.search(r'data-rc="(\d+)"', tag)
        cwd = re.search(r'data-cwd="([^"]*)"', tag)
        cmds = [html.unescape(line).strip() for line in re.sub(r"<[^>]+>", "", body).splitlines()]
        out.append({
            "scope": attrs,                      # repo | cleanroom
            "cmds": [c for c in cmds if c],
            "expect": html.unescape(expect.group(1)) if expect else "",
            "rc": int(rc.group(1)) if rc else 0,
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


def _cleanroom_prepare(base: Path) -> tuple[Path, str]:
    """搭一个「新人拿旧仓接入」的临时环境（R19 的被测对象）。

    * 主角仓 `my-repo`：有历史（brownfield 形态），并故意埋一把**示例密钥**——
      使用册第 4 步的教学主线就是「看到 g03 的 BLOCK 并学会处置」，没有它，
      188 行的 13/14 与 209 行的 BLOCK 都无从断言；
    * 兄弟仓 `another-repo`：第 7 步 `projects add ../another-repo` 的登记对象；
    * 独立 venv：`pip install allin-governance` 要真的从 PyPI 装一次（验收
      「Successfully installed」），宿主解释器已装过会打出 Requirement already
      satisfied，expect 永远不命中。
    """
    repo = base / "my-repo"
    sibling = base / "another-repo"
    for d in (repo, sibling):
        d.mkdir(parents=True)
    (repo / "README.md").write_text(
        "# my-repo\n\n一个带着历史包袱的旧仓（cleanroom 演练）。\n", encoding="utf-8")
    (repo / "legacy.py").write_text('TOKEN = "sk-proj-abc123def456ghi789jkl012"\n', encoding="utf-8")  # gov-credentials: allow（cleanroom 演练夹具）
    (sibling / "README.md").write_text("# another-repo\n", encoding="utf-8")
    for d in (repo, sibling):
        _git_sh(d, ["init"])
        _git_sh(d, ["add", "-A"])
        _git_sh(d, ["-c", "user.email=cleanroom@local", "-c", "user.name=cleanroom",
                    "commit", "-qm", "legacy state"])
    venv = base / ".venv"
    subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True, capture_output=True)
    venv_py = venv / "Scripts" / "python.exe"
    if not venv_py.is_file():
        venv_py = venv / "bin" / "python"
    return repo, str(venv_py)


def _git_sh(cwd: Path, args: list[str]) -> tuple[int, str]:
    proc = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or proc.stderr).strip()


def run(repos: Path, *, full: bool = False, scope: str = "repo") -> int:
    doc = GUIDE_DIR / ("use.html" if scope == "cleanroom" else "dev.html")
    blocks = [b for b in _blocks(doc) if b["scope"] == scope]
    if not blocks:
        print(f"{doc.name} 里没有 data-run={scope} 的块", file=sys.stderr)
        return 2
    venv_py = ""
    if scope == "cleanroom":
        import tempfile

        base = Path(tempfile.mkdtemp(prefix="agent-guide-cleanroom-"))
        repos, venv_py = _cleanroom_prepare(base)
        print(f"[cleanroom] 临时使用者环境：{base}（保留供查看，确认后手动删）")
    ran = skipped = 0
    started = time.monotonic()
    for block in blocks:
        if block["slow"] and not full:
            print(f"  [skip] {' && '.join(block['cmds'])}（慢命令，--full 才跑）")
            skipped += 1
            continue
        where = repos / block["cwd"] if block["cwd"] else repos
        for cmd in block["cmds"]:
            cmd = cmd.replace("{py}", _py(where))
            if scope == "cleanroom" and cmd.startswith("python "):
                # 指南里的 python 是「使用者刚装好包的那个解释器」：cleanroom 里即独立 venv
                cmd = '"' + venv_py + '" ' + cmd[len("python "):]
            if scope == "cleanroom" and " ~" in cmd:
                # 指南写 `secrets-scan ~`（bash 习惯）；cleanroom 的 subprocess 在 Windows
                # 上走 cmd.exe，不展开 ~，实测报「路径不存在」exit 3。家目录是 runner
                # 知道的事实，就地替换——正文保留 ~（对人类读者仍然直观）。
                cmd = cmd.replace(" ~", ' "' + str(Path.home()) + '"')
            proc = subprocess.run(cmd, shell=True, cwd=str(where), capture_output=True,
                                  text=True, encoding="utf-8", errors="replace",
                                  timeout=900 if scope == "cleanroom" else None,
                                  env={**os.environ, "PYTHONIOENCODING": "utf-8"})
            out = (proc.stdout or "") + (proc.stderr or "")
            if proc.returncode != block["rc"] or (block["expect"] and block["expect"] not in out):
                print(f"FAIL {cmd}")
                print(f"  exit={proc.returncode}  cwd={where}")
                for line in out.splitlines()[:15]:
                    print("  " + line)
                if block["expect"] and block["expect"] not in out:
                    print(f"  期望输出含：{block['expect']!r}")
                if block["rc"]:
                    print(f"  期望退出码：{block['rc']}（教学演示块：这条故意红）")
                return 1
            ran += 1
            print(f"  ok   {cmd}")
    minutes = (time.monotonic() - started) / 60
    print(f"== guide run: 执行 {ran} 条，跳过 {skipped} 条，耗时 {minutes:.1f} 分钟"
          + ("（cleanroom 验收线 ≤ 3 分钟）" if scope == "cleanroom" else ""))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent guide", description="新人指南：构建 / 校验 / 跑命令")
    ap.add_argument("action", choices=["build", "check", "run", "versions"], nargs="?", default="check")
    ap.add_argument("--repos", default=str(REPOS))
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
