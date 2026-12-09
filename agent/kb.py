"""agent 的大脑：跨四仓聚合知识库。

分工（REC-074 的核心）：
- **各仓自建**：govrule 用 INDEX，其它仓走 `--walk`（allin 的 INDEX 是分类表，不是逐篇条目）；
- **总入口只汇总**：agent 不解释文档内容，只合并 + 打 `repo` 标签 + 提供检索；
- **事实不复制**：索引是派生文件，原文仍在各仓；冲突靠 `repo` 字段与路径判定。

为什么不在 govrule 里做：知识库服务的是「总入口决策」，跨仓范围比判据层大；
govrule 只提供单仓索引能力，agent 负责装配——这是「入口只编排」的延伸。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

SCHEMA = "agent/kb/v1"
#: 源仓 → 是否走目录遍历（True 表示该仓没有逐篇 INDEX）
SOURCES = {
    "govrule": {"mode": "index"},
    # allin 的 docs/md、docs/records 是中文目录的 ASCII 别名，docs/历史 是冻结历史
    "allin": {"mode": "walk", "dirs": ["docs/规范", "docs/事实源", "docs/记录"]},
    "allin-governance": {"mode": "walk",
                         "dirs": ["README.md", "P0-report.md", "CHANGELOG.md", "PUBLISHING.md"]},
    "agent": {"mode": "walk", "dirs": ["README.md", "trust"]},
}


def _py(repo: Path) -> str:
    exe = repo / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return str(exe) if exe.is_file() else sys.executable


def build(govrule_repo: Path, repos_root: Path, out_dir: Path, *,
          write: bool = True) -> dict:
    """建索引。``write=False`` 时只在临时目录里算，不碰盘上产物（供 `check` 用）。

    为什么要这个开关：`check` 若调 `build()` 的写盘形态，会先把盘上文件覆盖成
    新内容再跟它自己比 —— 永远「一致」，是典型的自证假绿（2026-11-29 实测踩到）。
    """
    import tempfile
    work = Path(out_dir) if write else Path(tempfile.mkdtemp(prefix="kb-check-"))
    work.mkdir(parents=True, exist_ok=True)
    merged: list[dict] = []
    per_repo: dict[str, int] = {}
    as_of: dict[str, str] = {}
    for repo, cfg in SOURCES.items():
        root = repos_root / repo
        if not root.is_dir():
            per_repo[repo] = -1
            continue
        single = work / f"kb-{repo}.json"
        cmd = [_py(govrule_repo), "-m", "govrule", "kb", "build",
               "--root", str(root), "--index", str(single)]
        if cfg.get("mode") == "walk":
            cmd.append("--walk")
            dirs = cfg.get("dirs") or []
            if dirs:
                cmd += ["--walk-dirs", ",".join(dirs)]
        try:
            as_of[repo] = subprocess.run(["git", "rev-parse", "--short", "HEAD"],
                                         cwd=str(root), capture_output=True, text=True,
                                         timeout=10).stdout.strip()
        except Exception:                               # noqa: BLE001
            as_of[repo] = ""
        p = subprocess.run(cmd, cwd=str(govrule_repo), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=300)
        if p.returncode != 0 or not single.is_file():
            per_repo[repo] = -1
            continue
        data = json.loads(single.read_text(encoding="utf-8"))
        rows = data.get("records", [])
        seen: set[str] = set()
        for r in rows:
            # id 必须唯一：同名文件在不同目录下会撞（实测月账出现两次）
            r["repo"] = repo
            r["id"] = f"{repo}:{r['path']}"
            if r["id"] in seen:
                continue
            seen.add(r["id"])
            merged.append(r)
        per_repo[repo] = len(seen)

    # `_note` 必须**排第一**：g01 的生成物判据只看前 2048 字符里有没有 "do not edit"，
    # 写在末尾等于没写（实测：放末尾时 8 条盘符误报照旧）。
    payload = {"_note": "DO NOT EDIT — 派生索引（原文在各仓 docs/）。"
                        "标记沿用 g01 生成物判据：前 2048 字符含 do not edit 即豁免",
               "schema": SCHEMA, "count": len(merged), "by_repo": per_repo,
               "as_of": as_of,
               "records": merged}
    if not write:
        return payload
    out = out_dir / "kb.json"
    tmp = out.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + chr(10),
                    newline="\n",
                   encoding="utf-8")
    os.replace(tmp, out)
    return payload


def search(govrule_repo: Path, index: Path, q: str, budget: int = 4000) -> tuple[int, str]:
    p = subprocess.run([_py(govrule_repo), "-m", "govrule", "kb", "search",
                        "--root", str(govrule_repo), "--index", str(index),
                        "--query", q, "--budget", str(budget)],
                       cwd=str(govrule_repo), capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()


def federation_refs(repos_root: Path, q: str, limit: int = 6) -> list[dict]:
    """从 PKM 联邦 token 面找与 q 相关的仓声明（P1-3：检索引用）。

    引用面 = allin-PKM/catalog/federation-tokens.json（各仓 pkm.entry.yml 的摘要面）；
    找不到文件就返回空——PKM 不在场不是错误，只是没有联邦层可查。
    """
    f = repos_root / "allin-PKM" / "catalog" / "federation-tokens.json"
    if not f.is_file():
        return []
    try:
        payload = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    tokens = payload.get("tokens") or []
    ql = (q or "").lower()
    hits: list[dict] = []
    for tk in tokens:
        hay = " ".join(str(tk.get(k, "")) for k in ("repo", "kind", "domain", "id")).lower()
        if ql and ql in hay:
            hits.append(tk)
            if len(hits) >= limit:
                break
    return hits


#: 比对时剔除的易变字段：`as_of` 是「各仓当时的 HEAD」，不是索引内容。
_VOLATILE = ("as_of",)


def check(govrule_repo: Path, repos_root: Path, out_dir: Path) -> tuple[bool, str]:
    """重算一遍并与盘上的 kb.json 比内容（R4：生成物新鲜度）。

    「重新生成 + diff」是生成物的标准判据：陈旧的索引比没有索引更危险——
    它看起来是最新的，而 `brief` / `search` 会照着它回答。
    """
    fresh = build(govrule_repo, repos_root, out_dir, write=False)
    path = Path(out_dir) / "kb.json"
    if not path.is_file():
        return False, f"{path} 不存在（先跑 agent kb build）"
    disk = json.loads(path.read_text(encoding="utf-8"))
    a = {k: v for k, v in fresh.items() if k not in _VOLATILE}
    b = {k: v for k, v in disk.items() if k not in _VOLATILE}
    if a == b:
        return True, f"kb 与重算一致（{fresh['count']} 条）"
    diffs = []
    if a.get("count") != b.get("count"):
        diffs.append(f"count {b.get('count')} -> {a.get('count')}")
    if a.get("by_repo") != b.get("by_repo"):
        diffs.append(f"by_repo 变化：{b.get('by_repo')} -> {a.get('by_repo')}")
    ai = {r["id"]: r for r in a.get("records", [])}
    bi = {r["id"]: r for r in b.get("records", [])}
    added, removed = sorted(set(ai) - set(bi)), sorted(set(bi) - set(ai))
    changed = sorted(i for i in set(ai) & set(bi) if ai[i] != bi[i])
    if added:
        diffs.append(f"新增 {len(added)}：{added[0]}")
    if removed:
        diffs.append(f"消失 {len(removed)}：{removed[0]}")
    if changed:
        diffs.append(f"变更 {len(changed)}：{changed[0]}")
    return False, "kb 已过期：" + "；".join(diffs or ["见内容差异"])


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="kb", description="agent 大脑：跨仓知识库")
    ap.add_argument("action", nargs="?", default="search",
                    choices=["build", "check", "search", "stats"])
    ap.add_argument("--query", default="")
    ap.add_argument("--budget", type=int, default=4000)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    from .roots import DATA_ROOT, REPOS
    # 9c0019f 删掉旧的 root/repos_root 局部变量后，check/build/search 分支
    # 仍在引用 repos_root —— 真实入口一跑就 NameError。根只从 roots.py 取。
    repos_root = REPOS
    govrule = repos_root / "govrule"
    facts = DATA_ROOT / "facts"

    if args.action == "check":
        ok, detail = check(govrule, repos_root, facts)
        print(("kb-check: clean" if ok else "kb-check: STALE") + f"（{detail}）",
              file=sys.stdout if ok else sys.stderr)
        return 0 if ok else 1
    if args.action == "build":
        data = build(govrule, repos_root, facts)
        if args.json:
            print(json.dumps(data["by_repo"], ensure_ascii=False, indent=2))
        else:
            print("kb -> " + str(facts / "kb.json") + f"（{data['count']} 条）")
            for repo, n in data["by_repo"].items():
                print(f"  {repo:<18} {n if n >= 0 else 'N/A'}")
        return 0
    if args.action == "stats":
        idx = facts / "kb.json"
        if not idx.is_file():
            print("先跑 agent kb build", file=sys.stderr)
            return 2
        data = json.loads(idx.read_text(encoding="utf-8"))
        print(json.dumps({"count": data["count"], "by_repo": data["by_repo"]},
                         ensure_ascii=False, indent=2))
        return 0

    if not args.query:
        print("需要 --query（或先跑 agent kb build）", file=sys.stderr)
        return 2
    idx = facts / "kb.json"
    if not idx.is_file():
        build(govrule, repos_root, facts)
    rc, out = search(govrule, idx, args.query, args.budget)
    print(out)
    refs = federation_refs(repos_root, args.query)
    if refs:
        print("\n== 联邦声明（PKM catalog；本仓引用的知识资产面）==")
        for r in refs:
            repo_name = r.get('repo') or str(r.get('id', '')).split(':')[0]
            print(f"  {repo_name:<16} {r.get('kind', ''):<10} "
                  f"{r.get('domain', ''):<10} {r.get('id', '')}")
    return rc
