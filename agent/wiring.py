"""接线自检：四仓之间谁依赖谁、依赖还成不成立。

分层（REC-078）：
- L0 existence：证据文件与目标存在；
- L1 reference：import 边真 import 并取符号；CLI 边真跑 `--help` 断子命令；
- L2 contract：config 边解析必需键；snapshot 边比版本；
- runtime：workflow 类边额外检查「触发条件是否具备」（如 GitHub 远端），
  不具备时标 `runtime-unavailable`，**不算 pass**。

`.doc` 边不进来：两侧都是长期存在的 README/指南，存在性永真，纯噪音。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

EDGES = [
    {"id": "agent-pkm-genindex", "layer": "校验", "flow": "agent→allin-PKM", "from": "agent", "to": "allin-PKM",
     "kind": "call", "assert": "exists", "via": "agent/agent/check.py",
     "target": "allin-PKM/scripts/gen_index.py",
     "why": "生成物新鲜度判据调 gen_index --check（各仓 docs/INDEX.md）"},
    {"id": "agent-pkm-federation", "layer": "校验", "flow": "agent→allin-PKM", "from": "agent", "to": "allin-PKM",
     "kind": "call", "assert": "exists", "via": "agent/agent/check.py",
     "target": "allin-PKM/scripts/gen_federation.py",
     "why": "联邦视图新鲜度判据调 gen_federation --check"},
    {"id": "pkm-allin-entry", "layer": "读取", "flow": "allin-PKM→allin", "from": "allin-PKM", "to": "allin",
     "kind": "read", "assert": "exists", "via": "allin-PKM/scripts/gen_federation.py",
     "target": "allin/pkm.entry.yml",
     "why": "联邦视图 = f(各仓 pkm.entry.yml)，只引用不复制"},
    {"id": "agent-govrule-audit", "layer": "校验", "flow": "agent→govrule", "from": "agent", "to": "govrule", "kind": "call",
     "assert": "cli", "via": "agent/agent/audit.py",
     "module": "govrule", "sub": "identity", "why": "审计调 identity 子命令"},
    {"id": "agent-govrule-kb", "layer": "读取", "flow": "agent→govrule", "from": "agent", "to": "govrule", "kind": "call",
     "assert": "cli", "via": "agent/agent/kb.py",
     "module": "govrule", "sub": "kb", "why": "知识库调 kb 子命令"},
    {"id": "agent-governance-venv", "layer": "需求", "flow": "agent→allin-governance", "from": "agent", "to": "allin-governance",
     "kind": "call", "assert": "cli", "via": "agent/agent/__main__.py",
     "module": "allin_governance", "sub": "venv", "why": "venv 体检"},
    {"id": "agent-allin-kb", "layer": "读取", "flow": "agent→allin", "from": "agent", "to": "allin", "kind": "read",
     "assert": "exists", "via": "agent/agent/kb.py", "target": "allin/docs",
     "why": "知识库遍历 allin 文档"},
    {"id": "allin-governance-docs", "layer": "生产", "flow": "allin→allin-governance", "from": "allin", "to": "allin-governance",
     "kind": "import", "assert": "import", "via": "allin/tools/gate/docs_index.py",
     "target": "allin-governance/src/allin_governance/_gatesuite/runtime/docs_contract.py",
     "import": "allin_governance._gatesuite.runtime.docs_contract", "symbol": "read_text",
     "why": "文档契约判据"},
    {"id": "allin-governance-repocheck", "layer": "生产", "flow": "allin→allin-governance", "from": "allin", "to": "allin-governance",
     "kind": "import", "assert": "import", "via": "allin/tools/repo_hygiene.py",
     "target": "allin-governance/src/allin_governance/_repocheck",
     "import": "allin_governance._repocheck.scanctx", "symbol": "ProjectContext",
     "why": "仓体体检"},
    {"id": "govrule-allin-policy", "layer": "生产", "flow": "allin→govrule", "from": "govrule", "to": "allin", "kind": "config",
     "assert": "config", "via": "govrule/govrule/evaluator.py",
     "target": "allin/.govrule.yml", "keys": ["exclude"],
     "why": "读仓级政策，不写事实"},
    {"id": "govrule-agent-trust", "layer": "读取", "flow": "govrule→agent", "from": "govrule", "to": "agent", "kind": "config",
     "assert": "config", "via": "govrule/.github/workflows/release-verify.yml",
     "target": "agent/trust/keys", "keys": [], "runtime": "github-remote",
     "why": "发布后验证 checkout 信任根"},
    # 需求通道（用户 2026-11-29 定调：agent 带动需求）
    # 现状：需求登记在 agent/REQUIREMENTS.md，**由人转述**进 allin 的记录 / govrule 的计划。
    # 不自动写：allin 的 docs/记录 是「只增不改、由人裁决」的事实源，机器直接写会污染归属。
    # 因此这里如实标 gap（通道存在、自动化未做），不假装已接通。
    {"id": "agent-allin-demand", "from": "agent", "to": "allin", "kind": "demand",
     "layer": "需求", "flow": "agent→allin", "assert": "artifact",
     "via": "agent/REQUIREMENTS.md", "target": "allin/docs/记录",
     "why": "需求登记 → 人转述进 allin 事实源（未自动化）"},
    {"id": "agent-govrule-demand", "from": "agent", "to": "govrule", "kind": "demand",
     "layer": "需求", "flow": "agent→govrule", "assert": "artifact",
     "via": "agent/REQUIREMENTS.md", "target": "govrule/rules",
     "why": "能力缺口 → govrule 出判据（如 R3/R5/R6）"},

    # 未声明过的快照依赖：govrule 内嵌 governance 的门禁快照
    {"id": "govrule-governance-snapshot", "layer": "更新", "flow": "allin-governance→govrule", "from": "govrule", "to": "allin-governance",
     "kind": "snapshot", "assert": "snapshot",
     "via": "govrule/tools/gate/governance/GENERATED.json",
     "target": "allin-governance/VERSION",
     "why": "门禁快照随公共核升版（生产带动更新）"},
]


def _contract(repo: Path) -> dict:
    p = repo / "agent.contract.yml"
    if not p.is_file():
        return {"ok": False, "reason": "缺 agent.contract.yml"}
    fields = {}
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        if ":" in line and not line.startswith(("#", " ")):
            k, v = line.split(":", 1)
            fields[k.strip()] = v.strip()
    return {"ok": True, "role": fields.get("role", "")}


def _head(repo: Path) -> str:
    try:
        return subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
                              capture_output=True, text=True, timeout=8).stdout.strip()
    except Exception:                                   # noqa: BLE001
        return ""


def _py(repo: Path) -> str:
    exe = repo / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return str(exe) if exe.is_file() else sys.executable


def _check_import(repos: Path, edge: dict) -> tuple[bool, str]:
    target_repo = repos / edge["to"]
    src = target_repo / "src"
    if not src.is_dir():
        return False, f"缺 {src}"
    code = ("import importlib,sys;"
            f"m=importlib.import_module({edge['import']!r});"
            f"getattr(m,{edge['symbol']!r});print('ok')")
    p = subprocess.run([_py(target_repo), "-c", code], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=60,
                       env={**os.environ, "PYTHONPATH": str(src)})
    if p.returncode != 0:
        return False, (p.stderr or p.stdout).strip().splitlines()[-1][:120]
    return True, "import + symbol ok"


def _check_cli(repos: Path, edge: dict) -> tuple[bool, str]:
    repo = repos / edge["to"]
    p = subprocess.run([_py(repo), "-m", edge["module"], edge["sub"], "--help"],
                       cwd=str(repo), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=90)
    if p.returncode != 0:
        return False, (p.stderr or p.stdout).strip().splitlines()[-1][:120]
    return True, f"{edge['sub']} --help ok"


def _check_config(repos: Path, edge: dict) -> tuple[bool | None, str]:
    target = repos / edge["target"]
    if not target.exists():
        return False, f"缺 {edge['target']}"
    if edge.get("runtime") == "github-remote":
        remotes = subprocess.run(["git", "-C", str(repos / edge["from"]), "remote", "-v"],
                                 capture_output=True, text=True, timeout=8).stdout
        if "github" not in remotes:
            return None, "gap：无 GitHub 远端，workflow 不会触发（静态存在、运行不可达）"
    return True, "exists" + (" + runtime" if edge.get("runtime") else "")


#: 推进方向（用户 2026-11-29 定调）：
#:   agent 带动需求      agent → allin / allin-governance / govrule
#:   需求带动生产        allin → allin-governance / govrule
#:   生产带动更新        allin-governance → govrule
#: 只有「驱动」类边（需求/生产/更新）受此约束；读取/校验类不驱动，方向不限。
#: 这是把架构意图写成可执行判据（architecture fitness function）：
#: 画在图里的箭头不会漂，跑在检查里的会。
ALLOWED_FLOW = {
    ("agent", "allin"),
    ("agent", "allin-governance"),
    ("agent", "govrule"),
    ("allin", "allin-governance"),
    ("allin", "govrule"),
    ("allin-governance", "govrule"),
}
DRIVING = ("需求", "生产", "更新")


def direction_violations(edges: list[dict]) -> list[str]:
    bad = []
    for e in edges:
        if e.get("layer") not in DRIVING:
            continue
        flow = e.get("flow", "")
        pair = tuple(flow.split("→", 1)) if "→" in flow else ("", "")
        if pair not in ALLOWED_FLOW:
            bad.append(f"{e['id']}（{e.get('layer')}）：{flow or '未声明 flow'} 不在允许方向上")
    return bad


def _check_artifact(repos: Path, edge: dict) -> tuple[bool | None, str]:
    """需求类边：登记文件在就算「通道存在」，但交付靠人 → gap（不冒充 pass）。"""
    src = repos / edge["via"]
    tgt = repos / edge["target"]
    if not src.is_file():
        return False, f"缺需求登记：{edge['via']}"
    if not tgt.exists():
        return False, f"目标不存在：{edge['target']}"
    return None, f"通道存在（{edge['via']} → {edge['target']}），交付由人转述"

def _sha(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _sha_eol_agnostic(raw: bytes) -> str:
    """CRLF/LF 归一后再算——checkout 的 EOL 策略不该让完整性判据变红。"""
    return _sha(raw.replace(bytes((13, 10)), bytes((10,))))


def _ver_tuple(text: str) -> tuple:
    return tuple(int(x) if x.isdigit() else x for x in re.split(r"[.\-+]", text.strip()))


def _check_snapshot(repos: Path, edge: dict) -> tuple[bool | None, str]:
    """快照边：**先验完整性，再比版本关系**。

    两件事要分开（供应商清单的通行做法：manifest 只做正向强制，等于没人验「声称是否为真」）：

    * **完整性**（fail）：清单里每个文件的 sha256 必须对得上。手改过、拷了一半、
      EOL 被工具改写——都在这层露出来。容许 CRLF/LF 归一，不容许内容不同。
    * **版本关系**（gap，不是 fail）：快照落后上游是**发版后的正常状态**，只说明
      「还没跟版」，不说明判据坏了。旧实现在这里判红，于是每次发版都假红一次。
      —— 快照比上游还新才是异常（环境不对），那种才 fail。
    """
    gen = repos / edge["via"]
    ver = repos / edge["target"]
    if not gen.is_file() or not ver.is_file():
        return False, "缺快照或上游版本文件"
    try:
        data = json.loads(gen.read_text(encoding="utf-8"))
    except Exception:                                   # noqa: BLE001
        return False, "GENERATED.json 不可解析"
    snap = str(data.get("version") or "")
    if not snap:
        return False, "快照未记版本"

    files = data.get("files") or {}
    root = gen.parents[3] if len(gen.parents) > 3 else gen.parent
    bad: list[str] = []
    for rel, expect in files.items():
        path = root / rel
        if not path.is_file():
            bad.append(f"{rel}（缺失）")
        else:
            raw = path.read_bytes()
            if _sha(raw) != expect and _sha_eol_agnostic(raw) != expect:
                bad.append(rel)
                bad.append(rel)
        if len(bad) >= 3:
            break
    if bad:
        return False, (f"快照与其清单不符（{len(bad)} 处，如 {bad[0]}）"
                       "—— 被手改过或只拷了一半；重跑 init --force")

    up = ver.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    if snap == up:
        return True, f"snapshot {snap}（{len(files)} 文件哈希一致）"
    if _ver_tuple(snap) < _ver_tuple(up):
        return None, (f"快照 {snap} 落后上游 {up} —— 发版后的正常状态；"
                      "要跟版：allin-governance init --force govrule")
    return False, f"快照 {snap} 比上游 {up} 新 —— 源码落后于快照，环境不对"


def check(repos_root: Path) -> dict:
    rows = [{"repo": n, "present": (repos_root / n).is_dir(),
             "head": _head(repos_root / n), **_contract(repos_root / n)}
            for n in ("agent", "allin", "allin-governance", "govrule", "allin-PKM")]

    out = []
    for e in EDGES:
        ok, detail = False, ""
        try:
            if e["assert"] == "exists":
                ok, detail = (repos_root / e["target"]).exists(), "exists"
            elif e["assert"] == "import":
                ok, detail = _check_import(repos_root, e)
            elif e["assert"] == "cli":
                ok, detail = _check_cli(repos_root, e)
            elif e["assert"] == "config":
                ok, detail = _check_config(repos_root, e)
            elif e["assert"] == "artifact":
                ok, detail = _check_artifact(repos_root, e)
            elif e["assert"] == "snapshot":
                ok, detail = _check_snapshot(repos_root, e)
        except Exception as exc:                        # noqa: BLE001
            ok, detail = False, f"检查异常：{exc}"
        status = "ok" if ok else ("gap" if ok is None else "fail")
        out.append({**e, "ok": status == "ok", "status": status, "detail": detail})

    violations = direction_violations(out)
    kinds: dict[str, int] = {}
    for e in out:
        kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
    graph = ["graph LR"]
    for e in out:
        style = {"call": "-->", "import": "==>", "read": "-.->", "config": "--o",
                 "snapshot": "==>"}.get(e["kind"], "-->")
        graph.append(f"  {e['from']} {style}|{e['kind']}| {e['to']}")
    return {"repos": rows, "edges": out, "kinds": kinds,
            "direction": {"ok": not violations, "violations": violations,
                          "allowed": ["→".join(p) for p in sorted(ALLOWED_FLOW)]},
            "mermaid": chr(10).join(graph),
            "ok": all(r["present"] and r["ok"] for r in rows)
                  and not any(x["status"] == "fail" for x in out)
                  and not violations,
            "counts": {"ok": sum(1 for x in out if x["status"] == "ok"),
                       "gap": sum(1 for x in out if x["status"] == "gap"),
                       "fail": sum(1 for x in out if x["status"] == "fail")}}


def render(data: dict) -> str:
    lines = ["# 五仓接线", ""]
    lines += ["| 仓 | 存在 | HEAD | 契约 | 角色 |", "|---|---|---|---|---|"]
    for r in data["repos"]:
        lines.append(f"| {r['repo']} | {'yes' if r['present'] else 'NO'} | `{r['head']}` | "
                     f"{'yes' if r['ok'] else '**缺**'} | {(r.get('role') or '')[:36]} |")
    lines += ["", "| 层 | 驱动方向 | 从 | 到 | 类型 | 断言 | 状态 | 说明 |",
              "|---|---|---|---|---|---|---|---|"]
    for e in data["edges"]:
        mark = {"ok": "ok", "gap": "gap", "fail": "**FAIL**"}[e["status"]]
        lines.append(f"| {e.get('layer', '-')} | {e.get('flow', '-')} | {e['from']} | {e['to']} "
                     f"| {e['kind']} | {e['assert']} | {mark} | {e['detail']} |")
    d = data.get("direction") or {}
    lines += ["", f"方向判据：{'通过' if d.get('ok') else '**违反**'}（允许 "
                  + " / ".join(d.get("allowed", [])) + "）"]
    for v in d.get("violations", []):
        lines.append(f"- {v}")
    lines += ["", "```mermaid", data["mermaid"], "```", "",
              f"== wiring: {'pass' if data['ok'] else 'fail'} "
              f"({len(data['edges'])} 边：{data['counts']['ok']} ok / "
              f"{data['counts']['gap']} gap / {data['counts']['fail']} fail）"]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="wiring", description="五仓接线自检（分层断言）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    from .roots import REPOS
    data = check(REPOS)
    print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else render(data))
    return 0 if data["ok"] else 1
