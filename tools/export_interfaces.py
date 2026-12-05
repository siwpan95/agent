"""七仓接口目录导出器（统一接口标准 v0 的现状版落地，2026-12-06）。

**为什么不上 proto/gRPC**：7 仓是单机 CLI，套 RPC 是给自行车装涡轮（全哥：参考不是必做）。
现状下「统一接口标准」的真正痛点只有一个——**接口没有机器可读清单**（只能人读 --help）。
本脚本用 argparse 的 --help 标准格式（零侵入、零依赖）导出：

* ``docs/interfaces/interfaces.json`` —— 机读目录（仓 → 子命令 → 选项，两层递归）
* ``docs/interfaces/interfaces.md``   —— 人读表（从 JSON 生成，禁止手写）

兼容规则（与「增字段兼容 / 删改名升主版本」同构）：
* 新增子命令/选项 = **兼容**（--check 报 info，exit 0）；
* 删除/重命名子命令或选项 = **破坏**（--check exit 1）——删改名必须先升主版本再改基线。

用法：
    python tools/export_interfaces.py --write          # 生成/刷新目录
    python tools/export_interfaces.py --check          # 与提交的目录对比
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]          # agent 仓根
REPOS_ROOT = ROOT.parent
OUT_DIR = ROOT / "docs" / "interfaces"

# 七仓的入口（与 four-repo-env/docs/接口清单-7仓 同口径；换版后以实测为准）
# (name, python_exe_rel, entry_args, cwd_rel)
ENTRIES = [
    ("govrule", "govrule/.venv/Scripts/python.exe", ["-m", "govrule"], "govrule"),
    ("agent", "agent/.venv/Scripts/python.exe", ["-m", "agent"], "agent"),
    ("allin", "allin/.venv/Scripts/python.exe", ["allin_cli.py"], "allin"),
    ("allin-governance", "allin-governance/.venv/Scripts/python.exe", ["-m", "allin_governance"], "allin-governance"),
    ("allin-PKM", "govrule/.venv/Scripts/python.exe", ["scripts/gen_index.py"], "allin-PKM"),
    ("peasy-ai", "govrule/.venv/Scripts/python.exe", ["-m", "easy_ai"], "peasy-ai"),
    ("ai-dacao", "govrule/.venv/Scripts/python.exe", ["main.py"], "ai-dacao"),
]

# 顶层 -> 一层子命令 的 usage 特征：`{a,b,c} ...`（choices 花括号如 --platform {nt,posix}
# 后面没有 `...`，不能当子命令——2026-12-06 首跑实测踩到）
_BRACE = re.compile(r"\{([a-z0-9][a-z0-9,\-]*)\}\s*\]?\s*\.\.\.")
_OPT = re.compile(r"(?<![\w-])(--[a-z][a-z0-9\-]*)")


def _run_help(exe: str, args: list[str], cwd: Path) -> str:
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONPATH=os.environ.get("PYTHONPATH", ""))
    # peasy-ai 用 src 布局：PYTHONPATH 注入
    if "easy_ai" in " ".join(args):
        env["PYTHONPATH"] = str(cwd / "src") + (os.pathsep + env["PYTHONPATH"] if env["PYTHONPATH"] else "")
    try:
        p = subprocess.run([exe, *args, "--help"], cwd=cwd, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=60, env=env)
        return p.stdout or p.stderr
    except (OSError, subprocess.SubprocessError):
        return ""


def _subcommands(help_text: str) -> list[str]:
    """从 usage 块里抓 {a,b,c}；只认 usage 段（避免描述里误伤）。"""
    head = help_text.split("\n\n", 1)[0]
    m = _BRACE.search(head)
    return [s.strip() for s in m.group(1).split(",") if s.strip()] if m else []


def _options(help_text: str) -> list[str]:
    return sorted({m for m in _OPT.findall(help_text) if m not in ("--help",)})


def _one_level(exe: str, base: list[str], cwd: Path) -> dict:
    text = _run_help(exe, base, cwd)
    subs = _subcommands(text)
    node: dict = {"options": _options(text)}
    if subs:
        node["subs"] = {}
        for s in subs:
            sub_text = _run_help(exe, [*base, s], cwd)
            sub_subs = _subcommands(sub_text)
            child: dict = {"options": _options(sub_text)}
            if sub_subs:                        # 深度 2（如 token compute）
                child["subs"] = {x: {"options": _options(_run_help(exe, [*base, s, x], cwd))}
                                 for x in sub_subs}
            node["subs"][s] = child
    return node


def collect() -> dict:
    catalog: dict = {"schema": "allin.interfaces/v0", "entries": {}}
    for name, exe_rel, entry, cwd_rel in ENTRIES:
        exe = str(REPOS_ROOT / exe_rel)
        cwd = REPOS_ROOT / cwd_rel
        if not Path(exe).is_file() or not cwd.is_dir():
            catalog["entries"][name] = {"error": "entry not found"}
            continue
        node = _one_level(exe, entry, cwd)
        catalog["entries"][name] = {"entry": " ".join(entry), **node}
    return catalog


def render_md(cat: dict) -> str:
    lines = ["# 七仓接口目录（生成物，禁止手改）", "",
             "> 由 `tools/export_interfaces.py --write` 从各仓 `--help` 导出；",
             "> 兼容规则：新增子命令/选项 = 兼容；删除/重命名 = 破坏（--check exit 1）。", ""]
    for name, node in cat["entries"].items():
        if node.get("error"):
            lines += [f"## {name}", "", f"- 入口缺失：{node['error']}", ""]
            continue
        subs = node.get("subs") or {}
        lines += [f"## {name}", "", f"入口：`{node['entry']} --help`；子命令 {len(subs)} 个", "",
                  "| 子命令 | 选项 | 子子命令 |", "|---|---|---|"]
        for s, child in sorted(subs.items()):
            opts = " ".join(child.get("options") or []) or "-"
            sub2 = " ".join(sorted((child.get("subs") or {}).keys())) or "-"
            lines.append(f"| `{s}` | {opts} | {sub2} |")
        lines.append("")
    return "\n".join(lines)


def diff(old: dict, new: dict) -> tuple[list[str], list[str]]:
    """返回 (兼容新增, 破坏性变更)。"""
    compatible, breaking = [], []

    def walk(oname: str, o: dict, n: dict, path: str) -> None:
        osubs, nsubs = o.get("subs") or {}, n.get("subs") or {}
        for s in sorted(set(osubs) - set(nsubs)):
            breaking.append(f"{oname}: 子命令删除/重命名 `{path}{s}`")
        for s in sorted(set(nsubs) - set(osubs)):
            compatible.append(f"{oname}: 新增子命令 `{path}{s}`")
        for s in sorted(set(osubs) & set(nsubs)):
            walk(oname, osubs[s], nsubs[s], f"{path}{s}.")
        for opt in sorted(set(o.get("options") or []) - set(n.get("options") or [])):
            breaking.append(f"{oname}: 选项删除/重命名 `{path}{opt}`")
        for opt in sorted(set(n.get("options") or []) - set(o.get("options") or [])):
            compatible.append(f"{oname}: 新增选项 `{path}{opt}`")

    for name in sorted(set(old.get("entries") or {}) | set(new.get("entries") or {})):
        if name not in (new.get("entries") or {}):
            breaking.append(f"{name}: 仓从目录消失")
            continue
        if name not in (old.get("entries") or {}):
            compatible.append(f"{name}: 新增仓")
            continue
        walk(name, old["entries"][name], new["entries"][name], "")
    return compatible, breaking


def main() -> int:
    ap = argparse.ArgumentParser(description="七仓接口目录导出（统一接口标准 v0 现状版）")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if not args.write and not args.check:
        args.write = True

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUT_DIR / "interfaces.json"
    cat = collect()

    if args.check:
        if not json_path.is_file():
            print(f"[interfaces] 目录不存在：{json_path}（先 --write）", file=sys.stderr)
            return 1
        old = json.loads(json_path.read_text(encoding="utf-8"))
        compatible, breaking = diff(old, cat)
        for c in compatible:
            print(f"  + {c}")
        for b in breaking:
            print(f"  BREAK {b}")
        print(f"== interfaces: {len(compatible)} 兼容新增 / {len(breaking)} 破坏性变更")
        return 0 if not breaking else 1

    json_path.write_text(json.dumps(cat, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8", newline="\n")
    (OUT_DIR / "interfaces.md").write_text(render_md(cat), encoding="utf-8", newline="\n")
    n = sum(len(v.get("subs") or {}) for v in cat["entries"].values())
    print(f"[interfaces] 写入 {json_path} 与 interfaces.md（{len(cat['entries'])} 仓 / {n} 子命令）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
