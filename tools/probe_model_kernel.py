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
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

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


def _kernel_admit(name: str) -> dict:
    """把命令名交给内核硬闸裁决（唯一真相源在 capabilities.yml）。

    P3 要求：模型输出是否可用由**内核**判，不由探针自判。
    探针只做「从自由文本里抠出命令名」，合法性一律问 `agent expertise admit`。
    内核不可用（未安装/非仓根）时 fail-loud 返回 error，不静默放行。
    """
    local = Path(__file__).resolve().parent.parent
    env = {"PYTHONPATH": str(local), "PYTHONIOENCODING": "utf-8"}
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "agent", "expertise", "admit", name, "--json"],
            cwd=str(local), capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=60, env={**os.environ, **env})
    except (OSError, subprocess.SubprocessError) as exc:
        return {"admitted": False, "reason": "kernel_unavailable",
                "detail": f"内核调用失败：{exc}", "allowed_commands": []}
    try:
        return json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return {"admitted": False, "reason": "kernel_unavailable",
                "detail": f"内核输出非 JSON（rc={proc.returncode}）：{(proc.stdout or '')[:200]}",
                "allowed_commands": []}


def judge(probe: dict, reply: str,
          admit=None) -> tuple[bool, str, str, dict | None]:
    """返回 (ok, detail, failure_kind, kernel_verdict)。

    failure_kind 的**命令类判定来自内核硬闸**（admit），不是探针自己猜：
    * `hallucinated_command`：内核拒绝（命令不在 capabilities.yml）
    * `wrong_command`：内核准入，但语义不是探针期望的那条
    * `bad_format` / `wrong_value` / `transport_error`：非命令类失败
    """
    admit = admit or _kernel_admit
    text = reply.strip()
    kind = ""
    kernel: dict | None = None
    if probe["check"] == "contains":
        ok = probe["expect"] in text
        kind = "" if ok else "wrong_value"
    elif probe["check"] == "json_obj":
        m = re.search(r"\{[^{}]*\}", text)
        if not m:
            return False, "no JSON object", "bad_format", None
        try:
            obj = json.loads(m.group(0))
        except json.JSONDecodeError as exc:
            return False, f"bad JSON: {exc}", "bad_format", None
        got = str(obj.get(probe["key"], "")).strip()
        if got:
            kernel = admit(got)
            if not kernel.get("admitted"):
                # 内核拒绝 → 幻觉命令；不再由探针自行比对清单
                kind = "hallucinated_command"
                ok = False
            else:
                ok = got == probe["expect"]
                kind = "" if ok else "wrong_command"
        else:
            ok, kind = False, "bad_format"
    else:
        ok, kind = False, "bad_format"
    return ok, f"expect={probe['expect']!r} got={text[:120]!r}", kind, kernel


def main() -> int:
    ap = argparse.ArgumentParser(description="用本地模型实测内核可消费性")
    ap.add_argument("--url", default="http://127.0.0.1:8765")
    ap.add_argument("--model", default="qwen2.5-0.5b-instruct")
    ap.add_argument("--timeout", type=float, default=120)
    ap.add_argument("--protocol", choices=["openai", "ollama"], default="openai",
                    help="ollama=用原生 /api/chat（本机 0.34.4 的 /v1 层并发时会超时）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    results = []
    for p in PROBES:
        kernel: dict | None = None
        try:
            reply = chat(args.url, args.model, p["system"], p["user"], args.timeout,
                         args.protocol)
            ok, detail, kind, kernel = judge(p, reply)
        except (urllib.error.URLError, OSError, ValueError) as exc:
            ok, detail, kind, reply = False, f"transport error: {exc}", "transport_error", ""
        item = {"id": p["id"], "cat": p["cat"], "pass": ok,
                "failure_kind": kind, "detail": detail, "reply": reply}
        if kernel is not None:
            item["kernel"] = {"admitted": kernel.get("admitted"),
                              "reason": kernel.get("reason"),
                              "authorization": kernel.get("authorization")}
        results.append(item)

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
            kv = r.get("kernel")
            gate = ""
            if kv is not None:
                gate = f" [kernel:{'admit' if kv.get('admitted') else kv.get('reason')}]"
            print(f"  [{mark}] {r['id']} {r['detail']}{suffix}{gate}")
        if kinds:
            print("  failure kinds: " + ", ".join(f"{k}={v}" for k, v in kinds.items()))
    return 0 if report["passed"] == report["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
