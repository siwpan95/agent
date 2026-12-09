"""五个确定性解释器：router / authorize / verdict / guard / refine。

全部是纯函数：输入 = expertise.yml 加载结果 + 事实参数，输出 = 结构化判定。
不含任何表内容（表在 yml），不持有事实（事实在 CLI 运行时），不调用模型。
"""
from __future__ import annotations

from typing import Any

from . import ExpertiseError, load


def admit_command(name: str, data: dict | None = None, *,
                  args: list[str] | None = None,
                  allowed: set[str] | None = None) -> dict:
    """命令白名单硬闸（fail-loud）：模型/自然语言给的命令名必须真实存在。

    业界依据（2026-12 调研）：tool-call 必须过 gateway 的 allowlist 校验，
    未知函数名一律拒绝（DeepInspect 五检查之二 / LangChain4j
    hallucinatedToolNameStrategy）。但**拒绝要带上可用清单**——模型可据此自愈，
    哑巴式失败只会让它继续瞎猜。

    `allowed` 缺省从 capabilities.yml agent 组反查（与路由表同源）。
    返回 admitted/admitted=False + reason + allowed_commands，调用方必须尊重 admitted。
    """
    from . import _capability_ids_group
    d = data or load()
    real = allowed if allowed is not None else _capability_ids_group("agent")
    name = (name or "").strip()
    if not name:
        return {"admitted": False, "reason": "empty_command",
                "detail": "命令名为空", "allowed_commands": sorted(real),
                "source": "expertise.admit_command"}
    if name not in real:
        return {"admitted": False, "reason": "hallucinated_command",
                "detail": (f"命令 {name!r} 不在 capabilities.yml agent 组"
                           f"（模型可能幻觉出不存在的命令；拒绝执行）"),
                "command": name, "allowed_commands": sorted(real),
                "source": "expertise.admit_command"}
    auth = authorize_command(name, d, args=args or [])
    return {"admitted": True, "command": name, "authorization": auth["level"],
            "judged": auth["judged"], "allowed_commands": sorted(real),
            "source": "expertise.admit_command"}


def route(text: str, data: dict | None = None, *,
          persona: str | None = None) -> dict:
    """意图 → 命令 + 授权级 + 一句话理由。无平台可跑。

    匹配策略（确定性，不调用模型）：按 g1 意图类里的关键词计分，取最高分；
    同分或零分 → 返回 need_clarify + 固定反问话术（不猜）。
    """
    d = data or load()
    intents = d["routing"]["intents"]
    # 意图类里出现的命令名与中文关键词作为匹配信号
    keywords = {
        "check": ["体检", "结论", "逐仓", "blocking", "判据"],
        "entry": ["落到哪个", "哪个仓", "入口", "选路"],
        "verify": ["校验", "完整性", "核对"],
        "audit": ["审计", "验签", "签名"],
        "wiring": ["接线", "通道", "11 边", "通不通"],
        "brief": ["简报", "态势", "一段式"],
        "facts": ["事实", "分区", "月账", "registry", "观测态"],
        "kb": ["知识库", "检索", "统计"],
        "tool": ["工具", "外部工具"],
        "ai": ["模型", "调模型", "问模型"],
        "capabilities": ["能力", "探活", "漂移", "清单"],
        "status": ["订单", "回执", "计数", "状态"],
        "doctor": ["venv", "环境", "体检环境"],
        "ledger": ["月账", "入账", "差额", "落账"],
        "hosts": ["gitee", "github", "pypi", "三侧", "一致性"],
        "rollout": ["发布", "回滚", "状态机", "掌权"],
        "flow": ["流程", "流转", "事件"],
        "task": ["任务", "拆解", "下发", "回收"],
        "cdp": ["浏览器", "自动化取数", "cdp"],
        "guide": ["指引", "说明", "怎么用", "指南"],
    }
    # 门面收窄：给定 persona 时只在其 scope 内评分，且 primary 命令加权。
    # 这不是让门面改判据，而是让「月账」这种词在月账门面里落到 ledger，
    # 而不是在 facts/status/ledger 之间反问——门面本来就是用来收窄空间的。
    scope_set: set[str] | None = None
    primary: set[str] = set()
    if persona:
        p = next((x for x in d.get("personas", []) if x.get("id") == persona), None)
        if p is None:
            raise ExpertiseError(f"未知门面 {persona!r}")
        raw = p.get("scope", "all")
        if raw != "all":
            scope_set = set(raw if isinstance(raw, list) else [raw])
        primary = set(p.get("primary", []))

    scores: dict[str, int] = {}
    for row in intents:
        cmd = row["command"]
        if scope_set is not None and cmd not in scope_set:
            continue
        # 只匹配用户原话里的显式关键词；不用 intent 文本反向匹配——
        # 否则「月账」出现在 facts 的 intent 描述里，任何句子都会给它加分。
        score = sum(1 for kw in keywords.get(cmd, []) if kw in text)
        if score and cmd in primary:
            score += 2  # 门面主责加权：同分时主责命令胜出
        scores[cmd] = score
    best = max(scores.values()) if scores else 0
    winners = [c for c, s in scores.items() if s == best]
    # 单命中且分数最高 → 直接落命令；多命中同分 → 反问（g1 判类规则 4）
    if best == 0 or len(winners) > 1:
        return {
            "need_clarify": True,
            "question": d["routing"].get("ambiguous_question", "我不替你猜。").format(
                candidates=" / ".join(winners) if winners else ""),
            "candidates": winners,
        }
    cmd = winners[0]
    # 硬闸：路由结果也必须过白名单（g1 表与 capabilities.yml 可能漂移，
    # 路由命中不等于命令真实存在——这是 route 与 admit 的双保险）。
    admit = admit_command(cmd, d)
    if not admit["admitted"]:
        return {"need_clarify": True, "question": d["routing"].get(
            "fallthrough_question", "我不替你猜。"),
            "candidates": [], "blocked": admit}
    result = {
        "need_clarify": False,
        "command": cmd,
        "authorization": admit["authorization"],
        "reason": next(r["intent"] for r in intents if r["command"] == cmd),
        "source": "expertise.yml:g1",
    }
    # conditional 命令只给了命令名、没给子命令 → 必须提示「确认要哪一项」，
    # 否则会把 ledger status（只读）当成 ledger push（外发）处理。
    row = next((r for r in d["verdict"]["commands"] if r["command"] == cmd), None)
    if row and "conditional" in str(row.get("write_disk")) + str(row.get("external")) + str(row.get("judged")):
        result["needs_args"] = True
        result["arg_options"] = [r.get("arg") or "(无参数)"
                                 for r in (d["verdict"].get("arg_levels", {}).get(cmd) or [])]
    return result


def authorize_command(command: str, data: dict | None = None, *,
                      args: list[str] | None = None) -> dict:
    """命令 → 授权级。纯查表 + G4 白名单 + G3 三轴。"""
    d = data or load()
    args = args or []
    verdict = next((r for r in d["verdict"]["commands"]
                    if r["command"] == command), None)
    if verdict is None:
        raise ExpertiseError(f"未知命令 {command!r}（不在 verdict 表内）")
    wl = set(d["readonly_whitelist"]["commands"])
    judged = str(verdict.get("judged", "no"))
    write = str(verdict.get("write_disk", "no"))
    external = str(verdict.get("external", "no"))
    # conditional 命令按首个参数定级（数据在 verdict.arg_levels）；
    # 未匹配到就保持保守 L2——宁可多问，不可把写操作当只读放行。
    arg_levels = (d.get("verdict", {}).get("arg_levels") or {}).get(command) or []
    matched = None
    if args:
        first = str(args[0])
        for row in arg_levels:
            if str(row.get("arg", "")) == first:
                matched = str(row.get("level"))
                break
    elif arg_levels:
        for row in arg_levels:
            if str(row.get("arg", "")) == "":
                matched = str(row.get("level"))
                break
    if matched and matched in ("L0", "L1", "L2"):
        level = matched
    elif write == "yes" or external == "yes" or "conditional" in (write, external, judged):
        level = "L2"
    elif command in wl or judged in ("yes", "only_check"):
        level = "L0"
    else:
        level = "L0"  # 其余只读视图
    # 判据Suffix：capabilities 带 --check 才是 L0 判据
    if command == "capabilities" and "--check" not in args:
        level = "L0"
    return {
        "command": command,
        "level": level,
        "judged": judged,
        "write_disk": write,
        "external": external,
        "readonly_whitelisted": command in wl,
        "source": "expertise.yml:g3+g4",
    }


def verdict_of(command: str, exit_code: int, data: dict | None = None, *,
               source: str = "cli", args: list[str] | None = None) -> dict:
    """退出码 → 绿/红/黄。boot 段与 CLI 段分开归因。"""
    d = data or load()
    args = args or []
    if source == "boot":
        mapping = d["verdict"]["exit_codes"]["boot"]
        return {"state": "red", "attribution": f"boot:{exit_code}",
                "meaning": mapping.get(str(exit_code), "unknown"),
                "source": "expertise.yml:g3:boot"}
    row = next((r for r in d["verdict"]["commands"]
                if r["command"] == command), None)
    if row is None:
        raise ExpertiseError(f"未知命令 {command!r}")
    judged = str(row.get("judged", "no"))
    mapping = d["verdict"]["exit_codes"]["judged"]
    raw = mapping.get(str(exit_code), "unknown")
    if judged == "no":
        return {"state": "yellow", "attribution": f"agent:{exit_code}",
                "meaning": "视图取到了，exit 0 不等于判据通过",
                "source": "expertise.yml:g3:trap2"}
    if judged == "only_check" and "--check" not in args:
        return {"state": "yellow", "attribution": f"agent:{exit_code}",
                "meaning": "capabilities 裸跑判不了红，必须带 --check",
                "source": "expertise.yml:g3:trap1"}
    state = {"green": "green", "red": "red"}.get(raw, "yellow")
    return {"state": state, "attribution": f"agent:{exit_code}",
            "meaning": raw, "source": "expertise.yml:g3"}


def guard(text: str, data: dict | None = None) -> dict:
    """自然语言 → 高危分类命中。命中即 L2，四步不许并步。"""
    d = data or load()
    hits = []
    for cat in d["highrisk"]["categories"]:
        # keywords 与 phrases 都做实际命中：phrases 是 g5 真身里的典型话术，
        # 例如「推一下」在 README / runbook 中明确承诺走四步拦截。
        keywords = list(cat.get("keywords") or [])
        phrases = [w for w in (cat.get("phrases") or []) if w not in keywords]
        signal_words = keywords + phrases
        matched = next((w for w in signal_words if w.lower() in text.lower()), None)
        if matched:
            hits.append({"id": cat["id"], "phrase": matched,
                         "signal": cat["signal"]})
    return {
        "hit": bool(hits),
        "hits": hits,
        "steps": d["highrisk"]["steps"],
        "never_auto_confirm": d["never_auto_confirm"] if "never_auto_confirm" in d
                              else d["highrisk"].get("never_auto_confirm", []),
        "source": "expertise.yml:g5",
    }


def refine_state(round_no: int, data: dict | None = None) -> dict:
    """自精炼预算与不变条件（状态机由 tasks.py 租约承载，这里只出判定）。"""
    d = data or load()
    b = d["refinement"]["budget"]
    stop = (round_no >= int(b["max_rounds"]) or
            round_no >= int(b["stop_if_same_command_rounds"]))
    return {
        "round": round_no,
        "max_rounds": b["max_rounds"],
        "stop": stop,
        "steps": d["refinement"]["steps"],
        "invariants": d["refinement"]["invariants"],
        "source": "expertise.yml:§10",
    }
