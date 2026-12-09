#!/usr/bin/env python3
"""wheel 新鲜度：构建出来的包，是不是**当前源码**的完整快照。

为什么需要（2026-12-09 三次同型事故）：
  1. agent 1.4.0：wheel 缺 `agent.expertise` 子包（packages 漏声明）
     → 装了就崩 `ImportError: cannot import name 'expertise'`
  2. allin-governance 2.6.0：ports 功能（+189 行）在 tag 之后提交，版本号没动
     → 包内无 `ports` 子命令
  3. govrule 2.2.2：wheel 缺 4 个模块（action_gate / owasp / prose / release_domain）
     + 5 个文件内容落后于源码（惰性导入，启动不崩、踩到才崩）

  三者共同点：**本机测试全绿，因为跑的是源码**。`tests/test_packaging.py` 能查①
  （声明 vs 目录），但查不出②③（构建快照过期）。要查那个，必须真的 build 一次，
  再逐文件比对——这正是本脚本做的事。

判据（任一不满足即 FAIL）：
  A 缺文件：源码里有、wheel 里没有（.py / .toml / .json 等代码与数据）
  B 内容旧：同名文件 hash 不同（说明构建配置排除了新内容，或被旧副本覆盖）
  C 幽灵文件：wheel 里有、源码里没有（改名/删文件后的残留）

**边界（实测后收窄，别当成万能判据）**：
本脚本每次都**重新构建**，所以它查的是「构建配置能不能把源码完整搬进包」，
**查不出「源码提交了但没发版」**——那是 release_doctor（tag 后有无改包源码的提交）的活。

反向测试也证明了这一点：在本机把 `packages` 里的 `agent.expertise` 删掉再构建，
wheel **仍然包含**它——当前 setuptools 对含 `__init__.py` 的子目录有自动发现兜底。
所以 1.4.0 缺 expertise 不能简单归因于「声明漏了」，更可能是**构建机环境差异**
（setuptools 版本 / 残留 egg-info / 旧 build 缓存）。本机复现不出来，如实记下。

用法：
    python ops/check_wheel_freshness.py --repo ../govrule
    python ops/check_wheel_freshness.py --repo . --json
    python ops/check_wheel_freshness.py --repo . --keep   # 保留临时 wheel 便于人工查

退出码：0 新鲜；1 有差异；3 构建失败（看 stderr）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

#: 参与比对的扩展名（包内代码与数据；不含 dist-info）
EXTS = {".py", ".toml", ".json", ".yml", ".yaml", ".txt", ".md"}

#: 默认排除：测试与构建脚本本就不该进 wheel，算作「缺文件」是误报。
#: 实测：allin-governance 的 _toolkit/test_*.py 有 129 个，全被误报成缺失。
EXCLUDE_DEFAULT = (
    r"(^|/)tests?/",
    r"(^|/)conftest\.py$",
    r"(^|/)test_[^/]*\.py$",
)


def declared_packages(repo: Path) -> list[str]:
    import re
    pj = repo / "pyproject.toml"
    if not pj.is_file():
        return []
    text = pj.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^packages\s*=\s*\[(.*?)\]", text, re.M | re.S)
    return re.findall(r'"([^"]+)"', m.group(1)) if m else []


def build_wheel(repo: Path, outdir: Path, python: str) -> Path:
    """构建前**必须**清掉 build/ —— 否则判据会被自己的缓存骗成 PASS。

    实测（2026-12-09）：把 agent.expertise 从 packages 里删掉再构建，
    wheel 里**仍然**有它——因为 `build/lib/agent/expertise/` 是上一次构建留下的，
    setuptools 复用了它。于是判据报「新鲜」，而真实的干净构建会缺这个子包
    （1.4.0 就是这么缺的）。

    这与「本机测试全绿因为跑的是源码」同族：**缓存制造的假绿**。
    """
    cached = repo / "build"
    if cached.is_dir():
        shutil.rmtree(cached, ignore_errors=True)

    subprocess.run([python, "-m", "build", "--wheel", "--outdir", str(outdir)],
                   cwd=str(repo), check=True, capture_output=True, text=True, timeout=600)
    wheels = sorted(outdir.glob("*.whl"))
    if not wheels:
        raise RuntimeError("构建完成但没产出 wheel")
    return wheels[-1]


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="wheel 新鲜度检查")
    ap.add_argument("--repo", default=".", help="仓路径")
    ap.add_argument("--python", default=sys.executable, help="用于构建的解释器")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--keep", action="store_true", help="保留临时目录")
    ap.add_argument("--exclude", action="append", default=[],
                    help="额外排除的正则（可多次；默认已排除 tests/ 与 test_*.py）")
    args = ap.parse_args(argv)

    repo = Path(args.repo).resolve()
    pkgs = declared_packages(repo)
    if not pkgs:
        print(f"{repo.name}: 无 packages 声明，跳过（不是 Python 发布仓）", file=sys.stderr)
        return 0

    tmp = Path(tempfile.mkdtemp(prefix="wheelfresh-"))
    try:
        try:
            wheel = build_wheel(repo, tmp, args.python)
        except subprocess.CalledProcessError as e:
            print(f"构建失败：{e.stderr[-500:] if e.stderr else e}", file=sys.stderr)
            return 3

        z = zipfile.ZipFile(wheel)
        names = set(z.namelist())
        pkg_dirs = [p.replace(".", "/") for p in pkgs]

        # src-layout 支持（2026-12-09 实测坑）：
        #   allin-governance 的源码在 `src/allin_governance/`，wheel 里是 `allin_governance/`。
        #   若不先定位源根，逐文件比对会把全部文件误报成「缺」（实测 129 个假红）。
        #   判据：<repo>/src/<首个包目录> 存在 → 源根是 src/，否则是仓根。
        src_root = repo
        if (repo / "src" / pkg_dirs[0]).is_dir():
            src_root = repo / "src"

        missing, stale, extra = [], [], []
        import re as _re
        excl = [_re.compile(x) for x in (*EXCLUDE_DEFAULT, *args.exclude)]

        # A/B：源码 → wheel
        for p in src_root.rglob("*"):
            if not p.is_file() or p.suffix not in EXTS:
                continue
            rel = p.relative_to(src_root).as_posix()
            if any(rx.search(rel) for rx in excl):
                continue
            if not any(rel == d or rel.startswith(d + "/") for d in pkg_dirs):
                continue
            if rel not in names:
                missing.append(rel)
            elif sha(z.read(rel)) != sha(p.read_bytes()):
                stale.append(rel)

        # C：wheel → 源码（只看包内代码/数据）
        for n in names:
            if n.endswith("/") or ".dist-info/" in n or n.endswith("RECORD"):
                continue
            if Path(n).suffix not in EXTS:
                continue
            if not any(n == d or n.startswith(d + "/") for d in pkg_dirs):
                continue
            if any(rx.search(n) for rx in excl):
                continue
            if not (src_root / n).is_file():
                extra.append(n)

        ok = not (missing or stale or extra)
        payload = {
            "repo": repo.name,
            "wheel": wheel.name,
            "files_in_wheel": len(names),
            "missing_from_wheel": missing,
            "stale_in_wheel": stale,
            "ghost_in_wheel": extra,
            "ok": ok,
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"{repo.name} / {wheel.name} / {len(names)} 文件")
            for label, items in (("缺文件（源码有、wheel 无）", missing),
                                 ("内容旧（hash 不同）", stale),
                                 ("幽灵文件（wheel 有、源码无）", extra)):
                if items:
                    print(f"  ! {label}：{len(items)}")
                    for it in items[:8]:
                        print(f"      {it}")
                    if len(items) > 8:
                        print(f"      … 另 {len(items) - 8} 个")
            print("PASS 新鲜：wheel 就是当前源码的快照" if ok
                  else "FAIL 不新鲜：先重新构建再发版（别把源码测试的绿当成包也绿）")
        return 0 if ok else 1
    finally:
        if args.keep:
            print(f"（临时目录保留：{tmp}）", file=sys.stderr)
        else:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
