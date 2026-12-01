"""构建路线 A 安装包（bundle）：三 wheel + 全量依赖闭包 + 哈希锁。

产物落 installer/bundle/（直接打 zip 即可挂 Release 附件）：
- bundle/wheels/*.whl            全量闭包：三本地包 + 传递依赖（目标平台标签）
- bundle/requirements-lock.txt   hash-checking mode 锁文件（每行 name==ver --hash=sha256:...）
- bundle/SHA256SUMS              同哈希的 sha256sum 兼容清单
- bundle/install.ps1             安装脚本（由源码复制）
- bundle/installer-manifest.yml  构建溯源：时间 / 三仓 commit / python·pip 版本 / 索引

用法：
    python installer/build_bundle.py [--repos <发布区根>] [--out installer/bundle] [--index <pypi 镜像>]

设计对应调研口径（2026-12-01）：依赖解析在联网准备期完成、目标机只做可验证的
本地安装（--no-index --find-links --require-hashes）；记录并验证哈希；不覆盖旧
环境（安装脚本拒绝覆盖，-Force 显式重建，旧环境留作回滚）。
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

#: (仓目录名, 是否本地包)。agent 自身也出包——它的代码面就是入口。
LOCAL_REPOS = ("agent", "govrule", "allin-governance")
DEFAULT_INDEX = "https://mirrors.cloud.tencent.com/pypi/simple"


def _run(cmd: list[str], cwd: Path | None = None) -> None:
    proc = subprocess.run(cmd, cwd=str(cwd) if cwd else None,
                          capture_output=True, text=True, shell=False)
    if proc.returncode != 0:
        raise SystemExit(f"[build] 命令失败（exit {proc.returncode}）：{' '.join(cmd)}\n{proc.stderr[-2000:]}")


def _git_rev(repo: Path) -> str:
    proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo),
                          capture_output=True, text=True, shell=False)
    return proc.stdout.strip() if proc.returncode == 0 else "unknown"


def _wheel_meta(path: Path) -> tuple[str, str]:
    """从 wheel 文件名解析 (规范名, 版本)。PEP 427：name-version-py3-..."""
    stem = path.name.split("-")
    name, version = stem[0], stem[1]
    return name.replace("_", "-").lower(), version


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="build_bundle", description="路线 A 安装包构建器")
    ap.add_argument("--repos", default=os.environ.get("AGENT_REPOS_ROOT", ""),
                    help="发布区根（默认 AGENT_REPOS_ROOT 或本仓并排位置）")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent / "bundle"))
    ap.add_argument("--index", default=DEFAULT_INDEX, help="闭包解析用索引（默认腾讯云镜像）")
    args = ap.parse_args(argv)

    here = Path(__file__).resolve().parent          # installer/
    repos_root = Path(args.repos) if args.repos else here.parent.parent
    out = Path(args.out)
    wheels = out / "wheels"
    if wheels.exists():
        shutil.rmtree(wheels)
    wheels.mkdir(parents=True)
    shutil.copy2(here / "install.ps1", out / "install.ps1")

    py = sys.executable

    # 1. 三本地包各出 wheel（--no-deps，保证本地包一定来自本仓源码）
    for repo in LOCAL_REPOS:
        repo_dir = repos_root / repo
        if not (repo_dir / "pyproject.toml").is_file():
            raise SystemExit(f"[build] 缺 pyproject：{repo_dir}")
        _run([py, "-m", "pip", "wheel", "--no-deps", "-q", "-w", str(wheels), "./"], cwd=repo_dir)
    print(f"[build/1] 三本地包 wheel 完成：{sorted(p.name for p in wheels.glob('*.whl'))}")

    # 2. 全量闭包：以三本地 wheel 为需求再解析一轮，传递依赖一并落 wheels/
    local_wheels = sorted(wheels.glob("*.whl"))
    _run([py, "-m", "pip", "wheel", "-q", "-w", str(wheels), "-i", args.index,
          *[str(w) for w in local_wheels]])
    n = len(list(wheels.glob("*.whl")))
    print(f"[build/2] 依赖闭包完成：wheels/ 共 {n} 个 wheel")

    # 3. 哈希锁：requirements-lock.txt（hash-checking mode）+ SHA256SUMS
    lock_lines, sums_lines = [], []
    for w in sorted(wheels.glob("*.whl")):
        digest = hashlib.sha256(w.read_bytes()).hexdigest()
        name, version = _wheel_meta(w)
        lock_lines.append(f"{name}=={version} --hash=sha256:{digest}")
        sums_lines.append(f"{digest}  wheels/{w.name}")
    (out / "requirements-lock.txt").write_text("\n".join(lock_lines) + "\n", encoding="utf-8")
    (out / "SHA256SUMS").write_text("\n".join(sums_lines) + "\n", encoding="utf-8")
    print(f"[build/3] 哈希锁完成：{len(lock_lines)} 条")

    # 4. 构建溯源
    pip_ver = subprocess.run([py, "-m", "pip", "--version"], capture_output=True, text=True).stdout.strip()
    manifest = [
        "# installer bundle 构建溯源（build_bundle.py 现场生成，禁止手写）",
        f"built_at: \"{datetime.now().astimezone().isoformat(timespec='seconds')}\"",
        f"index: {args.index}",
        f"python: {sys.version.split()[0]}",
        f"pip: {pip_ver.split()[-1] if pip_ver else 'unknown'}",
        "repos:",
    ]
    for repo in LOCAL_REPOS:
        manifest.append(f"  {repo}: \"{_git_rev(repos_root / repo)}\"")
    (out / "installer-manifest.yml").write_text("\n".join(manifest) + "\n", encoding="utf-8")
    print(f"[build/4] bundle 就绪：{out}")
    print("[build] 打 zip 即 Release 附件：installer/bundle/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
