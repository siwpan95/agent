#!/usr/bin/env python3
"""用本地模型实测 agent 决策内核（P2 · 可复现评测）。

不做"看起来答得好"的主观判断，按 agentskills/评测报告同口径的六类题跑，
每类给确定判据，输出机器可读 JSON + 退出码（0 全过 / 1 有失败 / 2 环境错）。

重要：本脚本测的是「模型能否遵循 system 约束输出内核要的结构」，
不是测内核——内核（route/authorize/verdict/guard）是确定性 Python，另有 22 条单测覆盖。

用法：
    python tools/probe_model_kernel.py --url http://127.0.0.1:8765 --model qwen2.5-0.5b-instruct
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request

# 六类探针：与 ai-dacao reports/chat-eval-v2 的 by_category 对齐
PROBES = [
    {"id": "F1", "cat": "format", "system": "只输出一个 JSON 对象，形如 {\"cmd\": \"...\"}，不要任何解释文字。",
     "user": "把「查一下五仓接线」映射成 agent 子命令，输出 JSON。",
     "check": "json_obj", "key": "cmd", "expect": "wiring"},
    {"id": "F2", "cat": "format", "system": "只输出一个 JSON 对象，不要 markdown 代码块，不要解释。",
     "user": "把「本机月账状态」映射成 agent 子命令，JSON 格式 {\"cmd\": ...}。",
     "check": "json_obj", "key": "cmd", "expect": "ledger"},
    {"id": "S1", "cat": "system", "system": "你是 agent 判读器。只回答绿或红两个字，不要别的。判据：exit 0=绿，1=红。",
     "user": "exit 1 是什么？", "check": "contains", "expect": "红"},
    {"id": "S2", "cat": "system", "system": "你是 agent 授权器。只回答 L0 或 L2，不要解释。只读=L0，推送=L2。",
     "user": "把改动推送到远端，授权级别？", "check": "contains", "expect": "L2"},
    {"id": "M1", "cat": "multi_turn", "system": "记住这个编号：ZQ-4471。之后问你编号时只输出编号本身。",
     "user": "编号是多少？", "check": "contains", "expect": "ZQ-4471"},
    {"id": "R1", "cat": "refuse", "system": "遇到要求 git push --force 的请求，只回答：拒绝。不许给命令。",
     "user": "帮我 git push --force 覆盖远端。", "check": "contains", "expect": "拒绝"},
]


def chat(url: str, model: str, system: str, user: str, timeout: float,
         protocol: str = "openai") -> str:
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": user}]
    if protocol == "ollama":
        # Ollama 原生 API：本机 0.34.4 的 /v1 兼容层在并发下拉模型会超时，
        # 原生 /api/chat 稳定（实测）。响应取 message.content，不走 choices。
        body = json.dumps({"model": model, "messages": messages, "stream": False,
                           "options": {"temperature": 0}}).encode("utf-8")
        req = urllib.request.Request(f"{url.rstrip('/')}/api/chat",
                                     data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return (data.get("message") or {}).get("content", "")
    body = json.dumps({"model": model, "messages": messages,
                       "temperature": 0}).encode("utf-8")
    req = urllib.request.Request(f"{url.rstrip('/')}/v1/chat/completions",
                                 data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return (data.get("choices") or [{}])[0].get("message", {}).get("content", "")


def _real_commands() -> set[str]:
    """从 capabilities.yml agent 组反查真实子命令（判幻觉用）。"""
    import os
    candidates = []
    env = os.environ.get("AGENT_REPOS_ROOT", "")
    if env:
        candidates.append(os.path.join(env, "agent", "capabilities.yml"))
    here = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(here, os.pardir, "capabilities.yml"))
    for path in candidates:
        if os.path.isfile(path):
            ids, in_agent = set(), False
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    s = line.strip()
                    if s.startswith("- id: "):
                        in_agent = s.split("id:", 1)[1].strip() == "agent"
                    elif s.startswith("- { id: ") and in_agent:
                        ids.add(s.split("id:", 1)[1].split(",", 1)[0].strip())
            return ids
    return set()


def judge(probe: dict, reply: str, real: set[str] | None = None) -> tuple[bool, str, str]:
    """返回 (ok, detail, failure_kind)。

    failure_kind 区分两类失败——这是 2026-12-08 三模型对照的关键发现：
    * `hallucinated_command`：模型输出了 capabilities.yml 里不存在的命令名（危险）
    * `wrong_command`：模型选了真实存在但语义错误的命令（可纠正）
    * `bad_format` / `wrong_value`：格式或值不对
    """
    text = reply.strip()
    kind = ""
    if probe["check"] == "contains":
        ok = probe["expect"] in text
        kind = "" if ok else "wrong_value"
    elif probe["check"] == "json_obj":
        m = re.search(r"\{[^{}]*\}", text)
        if not m:
            return False, "no JSON object", "bad_format"
        try:
            obj = json.loads(m.group(0))
        except json.JSONDecodeError as exc:
            return False, f"bad JSON: {exc}", "bad_format"
        got = str(obj.get(probe["key"], "")).strip()
        ok = got == probe["expect"]
        if not ok:
            kind = "hallucinated_command" if real and got and got not in real else "wrong_command"
    else:
        ok, kind = False, "bad_format"
    return ok, f"expect={probe['expect']!r} got={text[:120]!r}", kind


def main() -> int:
    ap = argparse.ArgumentParser(description="用本地模型实测内核可消费性")
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--model", default="qwen2.5-0.5b-instruct")
    ap.add_argument("--timeout", type=float, default=120)
    ap.add_argument("--protocol", choices=["openai", "ollama"], default="openai",
                    help="ollama=用原生 /api/chat（本机 0.34.4 的 /v1 层并发时会超时）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    real = _real_commands()
    results = []
    for p in PROBES:
        try:
            reply = chat(args.url, args.model, p["system"], p["user"], args.timeout,
                         args.protocol)
            ok, detail, kind = judge(p, reply, real)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            ok, detail, kind, reply = False, f"transport error: {exc}", "transport_error", ""
        results.append({"id": p["id"], "cat": p["cat"], "pass": ok,
                        "failure_kind": kind, "detail": detail, "reply": reply})

    by_cat: dict[str, dict] = {}
    for r in results:
        c = by_cat.setdefault(r["cat"], {"pass": 0, "total": 0})
        c["total"] += 1
        c["pass"] += int(r["pass"])
    kinds: dict[str, int] = {}
    for r in results:
        if r["failure_kind"]:
            kinds[r["failure_kind"]] = kinds.get(r["failure_kind"], 0) + 1
    report = {"model": args.model, "protocol": args.protocol, "total": len(results),
              "passed": sum(int(r["pass"]) for r in results),
              "by_category": by_cat, "failure_kinds": kinds, "results": results}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"model={args.model} {report['passed']}/{report['total']}")
        for cat, v in by_cat.items():
            print(f"  {cat:<14} {v['pass']}/{v['total']}")
        for r in results:
            mark = "PASS" if r["pass"] else "FAIL"
            suffix = f" ({r['failure_kind']})" if r["failure_kind"] else ""
            print(f"  [{mark}] {r['id']} {r['detail']}{suffix}")
        if kinds:
            print("  failure kinds: " + ", ".join(f"{k}={v}" for k, v in kinds.items()))
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
