"""agent —— 总控入口（控制面，不持有事实、不写被治理仓）。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    import yaml
except ImportError:                                # 零依赖降级：契约文件是很小的 YAML 子集
    yaml = None

ROOT = Path(__file__).resolve().parent.parent     # agent 仓根
REPOS = ROOT.parent                                # G:/repos
MANAGED = ("allin", "allin-governance", "govrule")
CONTRACT = "agent.contract.yml"


def _simple_yaml(text: str) -> dict:
    """极简 YAML 子集（key: value / 多行 |- 不用于契约），避免强制第三方依赖。"""
    out: dict = {}
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        v = v.strip().strip('"').strip("'")
        if v and not v.startswith(("[", "{")):
            out[k.strip()] = v
    return out


def read_contract(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    if yaml:
        data = yaml.safe_load(text) or {}
    else:
        data = _simple_yaml(text)
    if not isinstance(data, dict):
        raise ValueError(f"{path} 不是键值映射")
    return data


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent")
    sub = ap.add_subparsers(dest="cmd", required=True)
    entry = sub.add_parser("entry", help="总入口：选路到被治理仓")
    entry.add_argument("--repo", choices=MANAGED, help="要进入的仓")
    entry.add_argument("--list", action="store_true", help="列出被治理仓与入口")
    sub.add_parser("verify", help="核对三个仓的 agent.contract.yml")
    doc = sub.add_parser("doctor", help="总入口自检：各仓虚拟环境体检（委派 governance 能力）")
    doc.add_argument("--repo", choices=MANAGED, help="只查一个仓")
    doc.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    contracts = {name: REPOS / name / CONTRACT for name in MANAGED}

    if args.cmd == "doctor":
        import subprocess
        targets = [args.repo] if args.repo else list(MANAGED)
        rc_all = 0
        for name in targets:
            root = REPOS / name
            # 委派：能力在 governance，总入口只做选路与汇总（不自己实现体检）
            # 用被治理仓自己的解释器：能力装在它的 .venv 里，总入口不该替它选 Python
            py = root / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
            exe = str(py) if py.is_file() else sys.executable
            proc = subprocess.run(
                [exe, "-m", "allin_governance", "venv", "check",
                 "--root", str(root)] + (["--json"] if args.json else []),
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            out = (proc.stdout or "") + (proc.stderr or "")
            if "No module named allin_governance" in out or "invalid choice: 'venv'" in out:
                # 降级：没有公共核也算一种体检——只报「解释器能不能跑、pip 在不在」。
                # 桥接层（govrule）本就不该依赖公共核，不能因此判它不合格。
                probe = subprocess.run(
                    [exe, "-c", "import sys; print(sys.version.split()[0])"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace")
                pip = subprocess.run([exe, "-m", "pip", "--version"],
                                     capture_output=True, text=True, encoding="utf-8", errors="replace")
                ok = probe.returncode == 0
                ver = (probe.stdout or "").strip() or "-"
                print(f"== {name}: {'fallback' if ok else 'BROKEN'}（该仓无公共核，仅解释器/pip）"
                      f" python={ver} pip={'ok' if pip.returncode == 0 else 'MISSING'}")
                rc_all = rc_all or (0 if ok else 1)
                continue
            print(f"== {name} (exit {proc.returncode})")
            print(out.rstrip())
            rc_all = rc_all or proc.returncode
        return rc_all
    if args.cmd == "entry" and args.list:
        for name, path in contracts.items():
            state = "OK" if path.is_file() else "MISSING"
            print(f"{name:<20} {state:<8} {path}")
        return 0

    if args.cmd == "entry":
        path = contracts[args.repo]
        if not path.is_file():
            print(f"NO CONTRACT: {path}（总入口拒绝盲目路由）", file=sys.stderr)
            return 2
        c = read_contract(path)
        if c.get("controlled_by") != "agent":
            print(f"CONTRACT FAIL: {path} 未声明 controlled_by: agent", file=sys.stderr)
            return 2
        print(f"[{args.repo}] role={c.get('role', '-')} entry={c.get('entrypoint', '-')}")
        return 0

    bad = 0
    for name, path in contracts.items():
        if not path.is_file():
            print(f"FAIL {name}: 缺 {CONTRACT}")
            bad += 1
            continue
        try:
            c = read_contract(path)
        except Exception as exc:                       # noqa: BLE001
            print(f"FAIL {name}: 契约解析失败 {exc}")
            bad += 1
            continue
        problems = [k for k in ("schema", "repo", "role", "entrypoint", "controlled_by")
                    if not c.get(k)]
        if problems:
            print(f"FAIL {name}: 缺字段 {problems}")
            bad += 1
        else:
            print(f"OK   {name}: {c['role']}")
    if bad:
        print(f"== agent verify: {bad} 个仓契约不合规", file=sys.stderr)
        return 1
    print("== agent verify: 三仓契约齐备")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
