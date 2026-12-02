"""总入口的「先想再动手」：事实、知识、链条、契约四段合一。

边界（REC-074）：
- 只读：不缓存判定、不写回任何仓；
- **事实段落现场转发** allin 的联邦读（`facts.py`），本仓不留副本；
- 知识段落只给指针（id/摘要/路径），结论由调用者回读原文；
- 链条段落只报状态，不做通过/拒绝判定——判定是 govrule 的事。

为什么事实排在最前（2026-12-01，L5）：先知道「现在是什么状态」，再谈「该做什么」。
人会去翻四处台账，智能体不会——它只会读它被喂到的东西。所以「人读着累」和
「智能体读不到」是同一个问题的两面：写给人看的治理产物，对智能体等于不存在。
把事实做成一段机器可读的上下文，是 L5「执行移到消费点」的前置条件。

`--topic` 从必需改为可选：拿上下文的第一件事是「我在哪」，此时往往还没有主题。
"""
from __future__ import annotations

import json
from pathlib import Path

from .bridges import read_contract
from .chain import snapshot


def _contracts(repos_root: Path) -> list[dict]:
    """四仓入口契约的三角（role / owns / forbids）。

    复用 `bridges.read_contract` 而不是自己 `import yaml`：本仓 `dependencies = []`
    是硬约束（换机第一件事是能跑），而 `read_contract` 已经写好了「有 yaml 用 yaml、
    没有就走扁平解析」的降级。2026-12-01 实测：brief 自己 `import yaml` 时，
    仓内 venv 里跑 `python -m agent brief` 直接 ModuleNotFoundError——
    零依赖声明与实现不符，**只在本机装了 yaml 时才看不出来**。
    """
    rows = []
    for repo in ("govrule", "allin", "allin-governance", "agent"):
        try:
            d = read_contract(repos_root / repo)
        except (FileNotFoundError, ValueError, OSError):
            continue
        rows.append({"repo": repo, "role": d.get("role", ""),
                     "owns": d.get("owns", ""), "forbids": d.get("forbids", "")})
    return rows


def _knowledge(repos: Path, topic: str, budget: int) -> dict:
    """知识只给指针：直接问 govrule 的 kb search，本仓不重排它的结果。

    `raw` 原样保留文本形态，不在这里拆成结构化记录——拆就意味着本仓多一份
    检索口径，而口径重排过一次就会和 `govrule kb search` 说的不一样。
    """
    from . import kb as kb_mod
    from .roots import DATA_ROOT
    idx_dir = DATA_ROOT / "facts"
    idx = idx_dir / "kb.json"
    govrule = repos / "govrule"
    if not idx.is_file():
        try:
            kb_mod.build(govrule, repos, idx_dir)
        except Exception as exc:                        # noqa: BLE001
            return {"query": topic, "budget": budget, "exit": None, "raw": "",
                    "note": f"kb 建索引失败：{type(exc).__name__}: {str(exc)[:120]}"}
    rc, out = kb_mod.search(govrule, idx, topic, budget)
    return {"query": topic, "budget": budget, "exit": rc, "raw": out,
            "note": "govrule kb search 目前只有文本输出；要结构化得先改 govrule，本仓不重排"}


def _facts_lines(fx: dict | None, err: str) -> list[str]:
    """把联邦读的 payload 压成几行——只排版，不重算（值全部来自 payload）。"""
    if fx is None:
        return [f"  [FAIL] 事实读不到：{err}",
                "  ← 这是「没读到」，不是「没有事实」；先修通道再谈状态"]
    out: list[str] = []
    fj = fx.get("facts_json") or {}
    out.append(f"  facts.json 时点 {fj.get('generated_at') or '—'}"
               f"｜机器 {fj.get('machines', '—')}｜卷 {fj.get('volumes', '—')}"
               f"｜端口 {fj.get('ports', '—')}｜项目 {fj.get('projects', '—')}"
               f"｜工具 {fj.get('tools', '—')}")
    m = fx.get("machines") or {}
    if m.get("error"):
        out.append(f"  机器 [FAIL] {m['error']}")
    else:
        out.append(f"  真机 {len(m.get('real') or [])}: {', '.join(m.get('real') or []) or '—'}"
                   f"　归档 {len(m.get('archive') or [])}: {', '.join(m.get('archive') or []) or '（无）'}")
    fs = fx.get("fact_sources") or {}
    out.append(f"  事实源 md {fs.get('count', '—')} 份"
               f"（带时点 {fs.get('dated', '—')}，最新 {fs.get('latest') or '—'}）")
    bom = fx.get("bom") or {}
    if bom.get("error"):
        out.append(f"  BOM [FAIL] {bom['error']}")
    else:
        out.append(f"  BOM 最新 {bom.get('latest') or '—'}（共 {bom.get('count', '—')} 份）")
        for name, c in (bom.get("components") or {}).items():
            out.append(f"    {name:<18} {c.get('commit') or '?':<10} v{c.get('version') or '?'}")
    issues = fx.get("cross_check") or []
    if not issues:
        out.append("  交叉校验：一致（同一事实在多处出现无分歧）")
    else:
        out.append(f"  交叉校验：**{len(issues)} 处分歧**")
        for it in issues:
            detail = {k: v for k, v in it.items() if k != "fact"}
            out.append(f"    ⚠️ {it.get('fact')}: {json.dumps(detail, ensure_ascii=False)}")
    return out


def _sections(fx: dict | None, knowledge: dict | None, snap: dict,
              contracts: list[dict]) -> list[dict]:
    """四段的可校验投影：存在性 + 内容摘要，供 govrule 规则逐段检查。"""
    raw = {
        "facts": fx,
        "knowledge": knowledge,
        "chain": snap,
        "contracts": contracts,
    }

    def digest(value) -> str:
        import hashlib
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()

    specs = [
        ("facts", True, fx is not None),
        ("knowledge", False, knowledge is not None),
        ("chain", True, bool((snap or {}).get("counts"))),
        ("contracts", True, bool(contracts)),
    ]
    return [{"id": sid, "required": required, "present": present,
             "digest": digest(raw[sid])}
            for sid, required, present in specs]


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(
        prog="brief", description="一段式上下文：事实 + 知识 + 链条 + 契约")
    ap.add_argument("--topic", help="知识检索主题（不给则跳过知识段）")
    ap.add_argument("--budget", type=int, default=1200)
    ap.add_argument("--json", action="store_true", help="机读：一份 payload 拿全四段")
    args = ap.parse_args(argv)

    from .roots import REPOS
    repos = REPOS

    from . import facts as facts_mod
    fx, ferr = facts_mod.payload(repos)
    snap = snapshot(repos / "govrule")
    contracts = _contracts(repos)
    knowledge = _knowledge(repos, args.topic, args.budget) if args.topic else None

    if args.json:
        print(json.dumps({
            "schema": "agent/brief/v1",
            "facts": fx,
            "facts_error": ferr or None,
            "knowledge": knowledge,
            "chain": snap,
            "contracts": contracts,
            "sections": _sections(fx, knowledge, snap, contracts),
        }, ensure_ascii=False, indent=2))
        # 读不到事实就是没拿到上下文：非 0，别让调用方以为「事实为空、一切正常」
        return 0 if fx is not None else 1

    print(f"# brief: {args.topic or '（未给 --topic，跳过知识段）'}\n")

    sections = _sections(fx, knowledge, snap, contracts)
    print("段校验：" + " / ".join(
        f"{s['id']}={'ok' if s['present'] else ('SKIP' if not s['required'] else 'FAIL')}"
        f"@{s['digest'][7:13]}" for s in sections) + "\n")

    print("## 事实（联邦读，现场转发，不搬运）")
    for line in _facts_lines(fx, ferr):
        print(line)

    print("\n## 知识（指针，需回读原文）")
    if knowledge is None:
        print("  （未给 --topic）")
    else:
        print(knowledge["raw"].rstrip() or "  （无命中）")

    print("\n## 链条状态（只报状态，不判定）")
    print(f"orders {snap['counts']['orders']} / runs {snap['counts']['runs']} / "
          f"receipts {snap['counts']['receipts']} / flow {snap['counts']['flow_events']}")
    for ch in snap["chains"][:5]:
        print(f"  {ch['order_id']} {ch['state']} receipt={ch['receipt_id'] or '-'} "
              f"gaps={','.join(ch['gaps']) or '-'}")

    print("\n## 四仓契约（谁拥有什么）")
    for c in contracts:
        print(f"- {c['repo']}: {c['role']}\n  owns={c['owns']} | forbids={c['forbids']}")
    return 0 if fx is not None else 1
