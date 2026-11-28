"""接线自检：四仓之间到底谁调谁、有没有断。

纪律：
- 只做**静态存在性**检查（文件/命令/契约字段），不执行被检查仓的重命令；
- 每条边都给出证据位置，断链时能直接跳过去看；
- 不判断业务对错——那是 govrule 判据层的事，这里只回答「线还在不在」。
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

#: (from, to, 说明, 证据文件, 需要在目标仓存在的东西)
EDGES = [
    ("agent", "govrule", "审计：调 identity/receipt 子命令", "agent/agent/audit.py",
     "govrule/govrule/identity.py"),
    ("agent", "govrule", "知识库：调 kb 子命令", "agent/agent/kb.py", "govrule/govrule/kb.py"),
    ("agent", "allin-governance", "venv 体检：调 venv check", "agent/agent/__main__.py",
     "allin-governance/src/allin_governance/_toolkit/venv_doctor.py"),
    ("allin", "allin-governance", "文档契约判据：import docs_contract",
     "allin/tools/gate/docs_index.py",
     "allin-governance/src/allin_governance/_gatesuite/runtime/docs_contract.py"),
    ("allin", "allin-governance", "仓体体检：import _repocheck",
     "allin/tools/repo_hygiene.py",
     "allin-governance/src/allin_governance/_repocheck"),
    ("govrule", "agent", "发布后验证：checkout 信任根（pin commit）",
     "govrule/.github/workflows/release-verify.yml", "agent/trust/keys"),
]


def _contract(repo: Path) -> dict:
    p = repo / "agent.contract.yml"
    if not p.is_file():
        return {"ok": False, "reason": "缺 agent.contract.yml"}
    text = p.read_text(encoding="utf-8", errors="replace")
    fields = {}
    for line in text.splitlines():
        if ":" in line and not line.startswith(("#", " ")):
            k, v = line.split(":", 1)
            fields[k.strip()] = v.strip()
    return {"ok": True, "role": fields.get("role", ""),
            "entrypoint": fields.get("entrypoint", ""),
            "version": fields.get("version", "")}


def _head(repo: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, timeout=8).stdout.strip()
    except Exception:                                   # noqa: BLE001
        return ""


def check(repos_root: Path) -> dict:
    rows = []
    for name in ("agent", "allin", "allin-governance", "govrule"):
        root = repos_root / name
        c = _contract(root)
        rows.append({"repo": name, "present": root.is_dir(), "head": _head(root), **c})

    edges = []
    for src, dst, why, evidence, need in EDGES:
        ev = repos_root / evidence
        target = repos_root / need
        edges.append({
            "from": src, "to": dst, "why": why,
            "evidence": evidence,
            "evidence_ok": ev.is_file(),
            "target_ok": target.exists(),
            "ok": ev.is_file() and target.exists(),
        })
    return {"repos": rows, "edges": edges,
            "ok": all(r["present"] and r["ok"] for r in rows) and all(e["ok"] for e in edges)}


def render(data: dict) -> str:
    lines = ["# 四仓接线", ""]
    lines.append("| 仓 | 存在 | HEAD | 契约 | 角色 |")
    lines.append("|---|---|---|---|---|")
    for r in data["repos"]:
        mark = "yes" if r["present"] else "NO"
        contract = "yes" if r["ok"] else "**缺**"
        lines.append(f"| {r['repo']} | {mark} | `{r['head']}` | {contract} | "
                     f"{(r.get('role') or '')[:40]} |")
    lines += ["", "| 从 | 到 | 用途 | 证据 | 目标 |", "|---|---|---|---|---|"]
    for e in data["edges"]:
        lines.append(f"| {e['from']} | {e['to']} | {e['why']} | "
                     f"{'ok' if e['evidence_ok'] else '**缺**'} `{e['evidence']}` | "
                     f"{'ok' if e['target_ok'] else '**缺**'} |")
    lines += ["", f"== wiring: {'pass' if data['ok'] else 'fail'}"]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="wiring", description="四仓接线静态自检")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = Path(__file__).resolve().parent.parent
    data = check(root.parent)
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(render(data))
    return 0 if data["ok"] else 1
