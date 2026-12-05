"""双通道补丁 2：计划级审批（plan_digest）—— agent 侧落地（2026-12-06）。

**问题**：peasy 的审批令牌已绑「工具 + 参数哈希」，但绑不住「计划」——
同一个工具、同一组参数，可以属于两个不同的计划（目标/依据/停止条件不同）；
批准了一个计划，不该放行另一个参数的同类计划。

**方案**（双通道「批准绑定内容」的最小实现）：
* proposal（计划）是 JSON：``{id, action, args, target, risk, evidence, stop}``；
* ``plan_digest`` = 整个 proposal 文件的 sha256（**内容定一切**，格式无关字段也计入）；
* ``approve --plan <f>``：算 digest → 调 peasy 的 approve（绑 args）→ 把
  ``{plan_digest, tool, peasy_token, at}`` 追加进本地台账（append-only jsonl）；
* ``call --plan <f> --approval <token>``：重算 digest → 与台账里同 token 的记录比对，
  **不一致即拒**（计划任一字节变化 → 批准作废）→ 一致才转发 peasy。

台账默认在 ``.agent/plan-approvals.jsonl``（仓内本地状态，不入库）。
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

LEDGER_ENV = "AGENT_PLAN_LEDGER"
DEFAULT_LEDGER = Path(".agent") / "plan-approvals.jsonl"

#: 动作风险分级表（双通道补丁 3，2026-12-06）。
#: 分级名与 peasy 的风险名对齐（read/net/exec/pay），语义映射到四档：
#:   auto     只读：免审批（可执行）
#:   log      可逆：执行并记录（免计划审批，台账仍记）
#:   approve  不可逆：必须计划审批（plan_digest 绑定）
#:   approve+ 敏感：计划审批 + 命令行显式 --confirm 二次确认
RISK_TIERS: dict[str, str] = {
    "read": "auto",           # 只读（时间/数学/读文件）
    "net": "log",             # 外部读（HTTP GET）——可逆但出网
    "exec": "approve",        # 执行/写（不可逆）
    "pay": "approve+",        # 支付/敏感（需二次确认）
}
_UNKNOWN_RISK = "approve"     # fail closed：未知风险名按最严处理（仍需计划审批）


def risk_tier(risk: str) -> str:
    """风险名 -> 分级档（未知按 approve，fail closed）。"""
    return RISK_TIERS.get(str(risk).strip().lower(), _UNKNOWN_RISK)


def needs_plan_approval(risk: str) -> bool:
    """该风险档是否必须计划审批（approve / approve+）。"""
    return risk_tier(risk) in ("approve", "approve+")


def needs_human_confirm(risk: str) -> bool:
    """该风险档是否需要命令行二次确认（approve+）。"""
    return risk_tier(risk) == "approve+"


def plan_digest(proposal_bytes: bytes) -> str:
    """计划内容摘要（tnt 口径：sha256: 前缀 + 全 64 hex）。"""
    return "sha256:" + hashlib.sha256(proposal_bytes).hexdigest()


def load_plan(path: str | Path) -> tuple[dict, bytes]:
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"proposal 不存在：{p}")
    raw = p.read_bytes()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"proposal 不是合法 JSON：{exc}") from None
    for key in ("action", "args", "risk"):
        if key not in data:
            raise ValueError(
                f"proposal 缺字段 {key!r}（需要 action/args/risk；risk 取值 {sorted(RISK_TIERS)}）")
    if str(data["risk"]).strip().lower() not in RISK_TIERS:
        raise ValueError(
            f"proposal.risk={data['risk']!r} 不在分级表内（{sorted(RISK_TIERS)}）")
    return data, raw


def _ledger_path() -> Path:
    p = Path(os.environ.get(LEDGER_ENV) or DEFAULT_LEDGER)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def record_approval(plan_sha: str, tool: str, token: str, proposal_path: str) -> None:
    entry = {"plan_digest": plan_sha, "tool": tool, "token": token,
             "proposal": str(proposal_path), "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    with open(_ledger_path(), "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def find_approval(token: str) -> dict | None:
    """按令牌找台账记录（后者优先：同令牌只该有一条）。"""
    p = _ledger_path()
    if not p.is_file():
        return None
    hit = None
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get("token") == token:
            hit = e
    return hit


def verify_plan_binding(token: str, plan_sha: str) -> None:
    """批准的计划 vs 要执行的计划：digest 必须一致，否则拒。"""
    rec = find_approval(token)
    if rec is None:
        raise ValueError("此令牌没有计划审批记录（请用 `agent tool approve --plan` 签发）")
    if rec.get("plan_digest") != plan_sha:
        raise ValueError(
            "批准的计划与执行的不一致（plan_digest 不符）——计划已变，批准作废，请重新审批")
