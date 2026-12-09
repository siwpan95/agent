#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""统一验证事件 —— agent 五个入口共用同一结构写 ledger。

理论依据（元宝 2026-12-09 报告 §九）：
  agent 的 verify / check / kb check / capabilities --refresh-fingerprints / audit
  不是五条便利命令，而是「独立重算」这一效应的五个入口。
  它们应产出同一结构的验证事件：谁验的、验了哪个 tnt、用什么算法、何时、结果，
  写进 ledger，可被第三方重放。

## 与 tnt 流通度的关系（关键，别搞混）

本模块记录的是**验证事件**，不是"tnt 被重算"的代名词：

| 事件类型 | 验的对象 | 算不算 tnt 流通方 |
|---|---|---|
| `tnt-recheck` | tnt token 的 digest（sop_tnt / govrule tnt.verify） | ✅ 算 |
| `contract-check` | agent.contract.yml 结构 | ❌ 不算（sop_tnt.independent_verifiers 只认 ok+tnt 事件） |
| `kb-consistency` | 知识库一致性 | ❌ 不算 |
| `fingerprint-refresh` | 指纹重算 | ⚠️ 若重算的是 tnt digest 则算 |
| `signature-audit` | run/receipt 签名 | ❌ 不算 |

**不伪造流通**：`event` 字段三态区分；`independent_verifiers()` 只统计
`event == "tnt-recheck"` 且 ok=True 的行——所以接进更多入口不会虚增流通度。

## schema（在 SOP/govrule 的 5 字段上扩展，向后兼容）

```
{ts, digest, verifier, ok, why, event, algorithm, trust_root, subject}
```

前 5 个字段是原有 schema，后 4 个是新增。老 reader（只看 ok/digest/verifier）
完全兼容。

## 用法

    from agent.flow_event import emit
    emit("tnt-recheck", verifier="agent:check", digest="sha256:…", ok=True,
         why="...", algorithm="sha256", trust_root="agent@<commit>", subject="SOP:sop_tnt.py")

    python -m agent.flow_event report <ledger>     # 汇总五类事件
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
from collections import Counter
from pathlib import Path

LEDGER_ENV = "TNT_FLOW_LEDGER"
DEFAULT_LEDGER = "~/.workbuddy/tnt-flow.jsonl"

# 唯一合法的五种入口（与 agent CLI 子命令一一对应）
EVENTS = ("tnt-recheck", "contract-check", "kb-consistency",
          "fingerprint-refresh", "signature-audit")

# 只有 tnt 重算事件计入流通度
TNT_RECHECK = "tnt-recheck"


def ledger_path(ledger: str | Path | None = None) -> Path:
    return (Path(ledger).expanduser() if ledger
            else Path(os.environ.get(LEDGER_ENV, DEFAULT_LEDGER)).expanduser())


def emit(event: str, *, verifier: str, digest: str, ok: bool, why: str,
         algorithm: str = "sha256", trust_root: str = "", subject: str = "",
         ledger: str | Path | None = None) -> dict:
    """写一条统一验证事件。写失败不阻断判据（证据尽力而为），返回写的记录。"""
    if event not in EVENTS:
        raise ValueError(f"未知事件类型 {event}；合法：{', '.join(EVENTS)}")
    rec = {"ts": datetime.datetime.now().isoformat(timespec="seconds"),
           "event": event, "verifier": verifier, "digest": digest,
           "ok": bool(ok), "why": why, "algorithm": algorithm,
           "trust_root": trust_root, "subject": subject}
    p = ledger_path(ledger)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
    return rec


def report(ledger: str | Path | None = None) -> dict:
    """五类事件的汇总 + 真流通方数（只算 tnt-recheck）。"""
    p = ledger_path(ledger)
    if not p.is_file():
        return {"ledger": str(p), "total": 0, "events": {}, "flow_verifiers": 0}
    events: Counter = Counter()
    flow: set[str] = set()
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
        except Exception:                                # noqa: BLE001
            continue
        ev = row.get("event", "tnt-recheck")             # 老账本无 event，按 tnt 重算兼容
        events[ev] += 1
        if ev == TNT_RECHECK and row.get("ok") is True:
            flow.add(row.get("verifier"))
    return {"ledger": str(p), "total": sum(events.values()),
            "events": dict(events), "flow_verifiers": len(flow)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="flow-event", description="统一验证事件账本")
    ap.add_argument("action", choices=["report"])
    ap.add_argument("ledger", nargs="?", default=None)
    args = ap.parse_args(argv)
    r = report(args.ledger)
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
