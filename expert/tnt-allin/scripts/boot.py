#!/usr/bin/env python3
"""PC1 入口：三层解析仓根与解释器，打印自证三行，转发 CLI。

仅标准库。自身失败：10 解释器 / 11 仓根 / 12 数据面；转发时原样透传 CLI 的 0-3。
"""
import os
import subprocess
import sys
from pathlib import Path

ENV_ROOT = "AGENT_REPOS_ROOT"
NAMES = ("agent", "allin", "allin-governance", "govrule", "allin-PKM")
AGENT, CAPS, DATA = "agent", "capabilities.yml", "allin"
VENV = (".venv", "Scripts", "python.exe")
PROBE = "import agent.roots as r; print(r.REPOS)"
HINTS = (
    "给四仓根下的 agent 仓建 .venv 并 pip install -e .",
    "设环境变量 " + ENV_ROOT + " 指向四仓根目录",
    "验 python -m agent --version 应 exit 0",
)


def run(cmd):
    """外部命令：成功回 stdout，任何失败回 None。"""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return (r.stdout.strip() or None) if r.returncode == 0 else None


def is_root(p):
    return p is not None and p.joinpath(AGENT, CAPS).is_file()


def venv_py(root):
    p = root.joinpath(AGENT, *VENV)
    return p if p.is_file() else None


def from_git():
    """L2：git 顶层 + cwd 父链探 agent/capabilities.yml。"""
    cands = []
    top = run(["git", "rev-parse", "--show-toplevel"])
    if top:
        t = Path(top)
        if t.name in NAMES:
            cands.append(t.parent)
        cands += [t, t.parent]
    cur = Path.cwd().resolve()
    cands += [cur, *cur.parents]
    return next((c for c in cands if is_root(c)), None)


def from_probe():
    """L3：候选解释器只作探测，绝不当执行器。"""
    env = os.environ.get(ENV_ROOT, "").strip()
    cur = Path.cwd().resolve()
    cands = []
    if env:
        cands.append(Path(env).joinpath(AGENT, *VENV))
    for base in [cur, *cur.parents]:
        cands += [base.joinpath(*VENV), base.joinpath(AGENT, *VENV)]
    cands.append(Path(sys.executable))
    for py in cands:
        if not py.is_file():
            continue
        got = run([str(py), "-c", PROBE])
        if got and is_root(Path(got)) and venv_py(Path(got)):
            return Path(got)
    return None


def resolve():
    env = os.environ.get(ENV_ROOT, "").strip()
    if env:
        p = Path(env)
        if is_root(p) and venv_py(p):
            return p, "L1"
    p = from_git()
    if p is not None:
        return p, "L2"
    p = from_probe()
    return (p, "L3") if p is not None else (None, "FAIL")


def red(code, msg):
    print("[boot][RED] " + msg, file=sys.stderr)
    for h in HINTS:
        print("  - " + h, file=sys.stderr)
    print("boot:%d" % code, file=sys.stderr)
    return code


def main(argv):
    root, layer = resolve()
    if root is None:
        return red(11, "仓根三层解析全失败（L1 env / L2 git / L3 editable 反推）")
    py = venv_py(root)
    if py is None:
        return red(10, "仓根已定位但仓内 venv 解释器不存在：" + AGENT + "/.venv/Scripts/python.exe")
    data = root.joinpath(DATA)
    if not data.is_dir():
        return red(12, "数据面缺失：" + DATA)
    print("INTERPRETER=" + str(py))
    print("REPOS_ROOT=" + str(root))
    print("DATA_ROOT=" + str(data))
    print("BOOT_LAYER=" + layer)
    sys.stdout.flush()
    if not argv:
        print("[boot][OK] 自证完成，未给参数故未转发 CLI")
        return 0
    env = dict(os.environ)
    env[ENV_ROOT] = str(root)
    print("[boot] forward: python -m agent " + " ".join(argv))

    # 外发子命令（tool / ai / cdp / hosts）挂死会无限等待；需要时用
    # BOOT_FORWARD_TIMEOUT=<秒> 设上限。默认不设 —— flow / guide run 等长任务
    # 不该被一个写死的超时误杀。超时走 boot 段 13，与 CLI 段 0–3 分开。
    tmo = os.environ.get("BOOT_FORWARD_TIMEOUT", "").strip()
    kw = {}
    if tmo:
        try:
            kw["timeout"] = float(tmo)
        except ValueError:
            return red(12, "BOOT_FORWARD_TIMEOUT 不是数字：%r" % tmo)

    try:
        r = subprocess.run([str(py), "-m", "agent", *argv], env=env, **kw)
    except subprocess.TimeoutExpired:
        return red(13, "转发超时 %s 秒；长任务可调大 BOOT_FORWARD_TIMEOUT 或去掉该变量" % tmo)
    except OSError as exc:
        return red(10, "解释器无法启动：%s" % exc)
    print("agent:%d" % r.returncode, file=sys.stderr)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
