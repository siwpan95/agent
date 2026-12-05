"""agent 的工具执行通道（A-3）—— 转发 peasy-ai 的行动层，agent 侧再守一层。

架构判断（2026-12-06）：
* 工具的沙箱/风险/审批属于 peasy-ai 的行动层（read/net 策略、审批令牌防重放、路径沙箱）；
* agent **不重实现工具**，只做执行通道：白名单 + 策略预检 + 转发 + 落痕迹；
* 双通道语义：模型（计划通道）只能**提议** tool_calls；执行（执行通道）必须经本通道，
  本通道拒绝绕过（未知工具/策略非 allow 且无批准 → 拒绝执行）。

已知边界（记入待办 A-3b）：
* mock / local-tiny 都不主动发 tool_calls——「模型发起 → agent 执行」的完整闭环
  需要一个 function-calling 模型；本模块先把执行通道建好，闭环待模型到位即通。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

DEFAULT_BIN = "peasy-ai"          # PATH 上的 console_script；或 AGENT_PEASY_BIN 指定


class ToolBridgeError(Exception):
    pass


def _bin() -> str:
    return os.environ.get("AGENT_PEASY_BIN") or DEFAULT_BIN


def _run(extra: list[str], timeout: float = 120.0) -> tuple[int, str, str]:
    exe = _bin()
    if shutil.which(exe) is None:
        raise ToolBridgeError(
            f"找不到 peasy-ai 可执行文件 {exe!r}（pip install -e peasy-ai 或设 AGENT_PEASY_BIN）")
    cmd = [exe, *extra]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ToolBridgeError(f"执行失败：{exc}") from None
    return p.returncode, p.stdout, p.stderr


def list_tools(config: str = "") -> list[dict]:
    """工具清单（含风险与策略判定）。policy: allow / ask / deny。"""
    extra = ["tool", "list", "--json"]
    if config:
        extra += ["--config", config]
    code, out, err = _run(extra)
    if code != 0:
        raise ToolBridgeError(f"tool list 失败（exit {code}）：{(err or out).strip()[:300]}")
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        raise ToolBridgeError(f"tool list 输出不是 JSON：{out.strip()[:200]}") from None
    return data if isinstance(data, list) else data.get("tools", [])


def _policy_of(tools: list[dict], name: str) -> dict | None:
    for t in tools:
        if t.get("name") == name:
            return t
    return None


def call_tool(name: str, args_json: str = "{}", approval: str = "",
              config: str = "", dry_run: bool = False) -> tuple[int, dict | str]:
    """执行一次工具调用。**先过 agent 侧的 gate，再转发 peasy**。

    gate 规则（与 peasy 的策略表同源，但本侧不信任单一裁决）：
    * 未知工具 → 拒绝（fail closed）；
    * policy=allow → 放行；
    * policy=ask/deny → 必须有 approval 令牌，否则拒绝（给明确原因）。
    """
    tools = list_tools(config)
    meta = _policy_of(tools, name)
    if meta is None:
        raise ToolBridgeError(f"未知工具：{name!r}（不在 peasy 工具表内，fail closed）")
    # peasy 的真实字段是 action（allow/ask/deny）；兼容 policy 别名
    policy = str(meta.get("action") or meta.get("policy") or "deny")
    if policy == "deny":
        # deny 是**策略禁止**，审批令牌不能解锁（令牌只解 ask 的"待批"）
        raise ToolBridgeError(f"工具 {name!r} 被策略禁止（policy=deny），审批令牌不能解锁")
    if policy != "allow" and not approval:
        raise ToolBridgeError(
            f"工具 {name!r} 策略={policy}，需要审批令牌（先 `agent tool approve {name} --args ...`）")
    extra = ["tool", "call", name, "--args", args_json, "--json"]
    if approval:
        extra += ["--approval", approval]
    if config:
        extra += ["--config", config]
    if dry_run:
        extra.append("--dry-run")
    code, out, err = _run(extra)
    payload = (out or err).strip()
    try:
        return code, json.loads(payload)
    except json.JSONDecodeError:
        return code, payload


def approve_tool(name: str, args_json: str = "{}", config: str = "") -> tuple[int, str]:
    """为一次具体调用签发审批令牌（绑定工具名与参数，防重放）。

    peasy 的 approve 没有 --json：令牌以 ``peasy1.`` 前缀打印在 stdout 末行。
    """
    extra = ["tool", "approve", name, "--args", args_json]
    if config:
        extra += ["--config", config]
    code, out, err = _run(extra)
    token = ""
    for line in reversed((out or "").strip().splitlines()):
        if line.strip().startswith("peasy"):
            token = line.strip()
            break
    if code != 0 or not token:
        return code, (err or out).strip()[:400]
    return 0, token


def run(args) -> int:
    """`agent tool {list,call,approve}`。"""
    try:
        if args.action == "list":
            tools = list_tools(args.config)
            if args.json:
                print(json.dumps(tools, ensure_ascii=False, indent=2))
                return 0
            print(f"{'名称':<14}{'风险':<8}{'策略':<8}说明")
            for t in tools:
                action = t.get("action") or t.get("policy") or "?"
                print(f"{t.get('name', '?'):<14}{t.get('risk', '?'):<8}"
                      f"{action:<8}{t.get('description', '')}")
            return 0
        if args.action == "call":
            plan = getattr(args, "plan", "") or ""
            if plan:
                from . import plan_approval
                proposal, raw = plan_approval.load_plan(plan)
                sha = plan_approval.plan_digest(raw)
                risk = str(proposal.get("risk", "")).lower()
                tier = plan_approval.risk_tier(risk)
                # 补丁 3：风险分级决定闸门深度
                if plan_approval.needs_plan_approval(risk):
                    plan_approval.verify_plan_binding(args.approval, sha)
                    if plan_approval.needs_human_confirm(risk) and not getattr(args, "confirm", False):
                        raise ValueError(
                            f"风险 {risk!r}（{tier}）需要 --confirm 二次确认后再执行")
                elif tier == "log":
                    print(f"[agent tool] 风险 {risk!r}（{tier}）：执行并记录", file=sys.stderr)
                code, data = call_tool(proposal["action"],
                                       json.dumps(proposal.get("args") or {}, ensure_ascii=False),
                                       args.approval, args.config, args.dry_run)
                print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else data)
                return code
            if not args.name:
                print("[agent tool] 需要工具名", file=sys.stderr)
                return 2
            code, data = call_tool(args.name, args.args, args.approval,
                                   args.config, args.dry_run)
            print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else data)
            return code
        if args.action == "approve":
            plan = getattr(args, "plan", "") or ""
            if plan:
                from . import plan_approval
                proposal, raw = plan_approval.load_plan(plan)
                sha = plan_approval.plan_digest(raw)
                code, data = approve_tool(proposal["action"],
                                          json.dumps(proposal.get("args") or {}, ensure_ascii=False),
                                          args.config)
                if code == 0 and isinstance(data, str):
                    plan_approval.record_approval(sha, proposal["action"], data, plan)
                    payload = {"plan_digest": sha, "tool": proposal["action"], "token": data}
                    print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else data)
                    return 0
                print(data, file=sys.stderr)
                return code
            if not args.name:
                print("[agent tool] 需要工具名", file=sys.stderr)
                return 2
            code, data = approve_tool(args.name, args.args, args.config)
            print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else data)
            return code
        print(f"[agent tool] 未知 action：{args.action}", file=sys.stderr)
        return 2
    except ToolBridgeError as exc:
        print(f"[agent tool] {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        # plan 绑定/校验类错误（计划已变、无审批记录、proposal 不合法）——
        # 属于"拒绝执行"，exit 2 而不是裸 traceback。
        print(f"[agent tool] {exc}", file=sys.stderr)
        return 2
