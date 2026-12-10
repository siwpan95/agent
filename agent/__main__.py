"""agent —— 总控入口（控制面，不持有事实、不写被治理仓）。"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .assembly import MANAGED, assemble
from .roots import REPOS
from . import __version__

# 根定位见 roots.py（单一事实来源）；REPOS 已含 AGENT_REPOS_ROOT 安装态回退。


def _build_parser() -> argparse.ArgumentParser:
    """把 parser 造出来，而不是在 main() 里顺手造。

    分开的理由不是好看：能力目录要能**反查真实子命令**（capabilities 的 C4，
    「活着的都登记了吗」）。反查必须问 parser 本身，不能正则扫源码——
    扫源码会漏掉变量拼出来的子命令，也会把注释里的 `sub.add_parser(` 算进去。
    """
    ap = argparse.ArgumentParser(
        prog="agent",
        description="四仓治理联邦总入口（控制面，不持有事实、不写被治理仓）")
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {__version__}", help="打印版本并退出")
    sub = ap.add_subparsers(dest="cmd", required=False)
    ck = sub.add_parser("check", help="四仓例行判据：逐个跑 govrule，任一 fail 即 exit 1")
    ck.add_argument("--json", action="store_true")
    entry = sub.add_parser("entry", help="总入口：五仓统一收敛（矩阵 / 选路 / 转派）")
    entry.add_argument("--repo", choices=MANAGED, help="要进入的仓")
    entry.add_argument("--list", action="store_true", help="列出被治理仓与入口")
    entry.add_argument("--matrix", action="store_true",
                       help="五仓统一矩阵：角色 / 入口 / 可转派性 / 转派命令")
    entry.add_argument("--run", action="store_true",
                       help="把 -- 之后的参数转派给该仓 entrypoint（退出码透传）")
    entry.add_argument("--dry-run", action="store_true", help="--run 时只打印将执行的命令")
    entry.add_argument("rest", nargs="*", help="--run 时透传给目标仓的参数")
    sub.add_parser("verify", help="核对三个仓的 agent.contract.yml")
    au = sub.add_parser("audit", help="用验证者信任根核对 run/receipt 签名（失败即 exit 1）")
    au.add_argument("--trust", default="trust/keys")
    au.add_argument("--json", action="store_true")
    au.add_argument("--limit", type=int, default=20)
    au.add_argument("--legacy", action="store_true")
    au.add_argument("--record", action="store_true")
    au.add_argument("--freshness-days", type=int, default=0)
    au.add_argument("--ca-review-days", type=int, default=0)
    wr = sub.add_parser("wiring", help="五仓接线静态自检（契约/证据/目标）")
    wr.add_argument("--json", action="store_true")
    br = sub.add_parser("brief", help="一段式上下文：事实 + 知识 + 链条 + 契约（只读）")
    br.add_argument("--topic", help="知识检索主题（不给则跳过知识段）")
    br.add_argument("--budget", type=int, default=1200)
    br.add_argument("--json", action="store_true", help="机读：一份 payload 拿全四段")
    fx = sub.add_parser("facts", help="三处事实源的联邦读（转发 allin，不搬运/不缓存）")
    fx.add_argument("--json", action="store_true", help="机读（payload 原样透传）")
    fx.add_argument("--strict", action="store_true", help="交叉校验有不一致即 exit 1")
    kb = sub.add_parser("kb", help="agent 大脑：跨仓知识库 build/check/search/stats")
    kb.add_argument("action", nargs="?", default="search",
                    choices=["build", "check", "search", "stats"])
    kb.add_argument("--query", default="")
    kb.add_argument("--budget", type=int, default=4000)
    kb.add_argument("--json", action="store_true")
    tool = sub.add_parser("tool", help="工具执行通道：list/call/approve（转发 peasy，agent 侧守 gate）")
    tool.add_argument("action", choices=["list", "call", "approve"])
    tool.add_argument("name", nargs="?", help="工具名（peasy 工具表内）")
    tool.add_argument("--args", default="{}", help="参数 JSON")
    tool.add_argument("--plan", default="", help="proposal JSON 路径（双通道补丁 2：批准绑定计划内容）")
    tool.add_argument("--confirm", action="store_true", help="二次确认（risk=pay 等 approve+ 档必需）")
    tool.add_argument("--approval", default="", help="审批令牌（policy=ask/deny 的工具需要）")
    tool.add_argument("--config", default="", help="peasy 配置（tools.enabled=true 才可用）")
    tool.add_argument("--dry-run", action="store_true", help="只走策略不执行")
    tool.add_argument("--json", action="store_true")
    ai = sub.add_parser("ai", help="接 AI：调 peasy-ai 的 OpenAI 兼容端点（一次对话，零副作用）")
    ai.add_argument("prompt", nargs="?", help="用户消息（不给则读 stdin）")
    ai.add_argument("--url", default=os.environ.get("AGENT_AI_URL", "http://127.0.0.1:8765"),
                    help="peasy-ai serve 地址（默认 127.0.0.1:8765 或 AGENT_AI_URL）")
    ai.add_argument("--model", default=os.environ.get("AGENT_AI_MODEL", "mock"),
                    help="模型名（默认 mock 或 AGENT_AI_MODEL）")
    ai.add_argument("--token", default=os.environ.get("AGENT_AI_TOKEN", ""),
                    help="Bearer token（非回环端点需要；默认 AGENT_AI_TOKEN）")
    ai.add_argument("--timeout", type=float, default=60.0)
    ai.add_argument("--json", action="store_true", help="机读：完整响应")
    cap = sub.add_parser("capabilities", help="能力目录：四仓清单 + 逐条探活")
    cap.add_argument("--check", action="store_true", help="逐条跑 --help，死的报 FAIL")
    cap.add_argument("--refresh-fingerprints", action="store_true",
                     help="重算并写回每条能力的模块哈希")
    cap.add_argument("--group", help="只查某一组")
    cap.add_argument("--json", action="store_true")
    st = sub.add_parser("status", help="链条视图：order → run → flow → receipt（只读，调子仓 CLI）")
    st.add_argument("--json", action="store_true")
    doc = sub.add_parser("doctor", help="总入口自检：各仓虚拟环境体检（委派 governance 能力）")
    doc.add_argument("--repo", choices=MANAGED, help="只查一个仓")
    doc.add_argument("--json", action="store_true")
    lg = sub.add_parser("ledger", help="本机月账：status 看差 / tick 按日追加（幂等、只增不改）")
    lg.add_argument("action", nargs="?", default="status",
                    choices=["status", "tick", "push", "install-automation"])
    lg.add_argument("--month", help="YYYY-MM（默认本月）")
    lg.add_argument("--host", help="机器标识（默认 hostname）")
    lg.add_argument("--source", help="WorkBuddy 根（默认 ~/WorkBuddy 或 ALLIN_WORKBUDDY_ROOT）")
    lg.add_argument("--ledger", help="账本路径（默认 docs/事实源/机器/<host>/月账/<月>.md）")
    lg.add_argument("--dry-run", action="store_true", help="tick 只打印将追加的内容")
    lg.add_argument("--max", type=int, default=31, help="tick 一次最多补几天（默认 31）")
    lg.add_argument("--today", action="store_true", help="tick 也结当天（默认留到明天）")
    lg.add_argument("--commit", action="store_true", help="tick 后本地提交（推送另见 ledger push）")
    lg.add_argument("--all", action="store_true", help="只读汇总各机最新入账日期")
    lg.add_argument("--json", action="store_true")
    hs = sub.add_parser("hosts", help="四仓在 gitee/GitHub/PyPI 的位置与拓扑缺口（只读）")
    hs.add_argument("--json", action="store_true")
    ro = sub.add_parser("rollout", help="掌权比例状态机（判定/状态/锁全内嵌）")
    ro.add_argument("--config", default="config/rollout.yml")
    ro.add_argument("action", nargs="?", default="validate",
                    choices=["show", "advance", "guard", "reverse", "validate"])
    ro.add_argument("--rule", help="被掌权的 rule_id（validate 不需要）")
    ro.add_argument("--new-divergence", action="store_true")
    ro.add_argument("--void-rate", type=float, default=0.0)
    ro.add_argument("--ref-unavailable", action="store_true")
    ro.add_argument("--json", action="store_true")
    fl = sub.add_parser("flow", help="allin 全流程巡检（转发 auto_flow；绝不 push）")
    fl.add_argument("--quick", action="store_true", help="只做同步核对 + 状态汇总")
    fl.add_argument("--no-fetch", action="store_true", help="跳过 git fetch（离线）")
    fl.add_argument("--with-platform", action="store_true", help="门禁额外跑 platform check/test/harness")
    fl.add_argument("--json", action="store_true")
    tk = sub.add_parser("task", help="任务编排器：账本 + 租约 + 未知结果阻断")
    tk.add_argument("--root", help="任务账本目录（默认 DATA_ROOT/.tasks）")
    tk.add_argument("action", nargs="?", default="list",
                    choices=["open", "status", "list", "acquire", "start", "finish",
                             "reconcile", "release"])
    tk.add_argument("--plan", help="open：JSON plan 路径")
    tk.add_argument("--id", help="任务 ID")
    tk.add_argument("--step", help="step ID")
    tk.add_argument("--lease", type=int, default=0, help="fencing token")
    tk.add_argument("--ok", action="store_true", help="finish：成功终态")
    tk.add_argument("--fail", action="store_true", help="finish：失败终态")
    tk.add_argument("--result", default="", help="finish：成功结果摘要")
    tk.add_argument("--reason", default="", help="finish：失败/对账理由")
    tk.add_argument("--decision", choices=["unknown", "safe-retry", "quarantine"], default="unknown")
    tk.add_argument("--json", action="store_true")
    cd = sub.add_parser("cdp", help="allin-console 只读 CDP 控制通道（doctor/targets/call）")
    cd.add_argument("action", nargs="?", default="doctor", choices=["doctor", "targets", "call"])
    cd.add_argument("--host", default="127.0.0.1", help="CDP 主机；只允许 loopback")
    cd.add_argument("--port", type=int, default=9222)
    cd.add_argument("--timeout", type=int, default=20)
    cd.add_argument("--target-id", default="", help="call：明确指定 page target id")
    cd.add_argument("--method", default="", help="call：只读白名单方法")
    cd.add_argument("--args-json", default="[]", help="call：JSON 数组参数")
    cd.add_argument("--write", action="store_true", help="call：允许写操作方法")
    cd.add_argument("--reason", default="", help="call：写操作理由（至少 8 字符）")
    cd.add_argument("--effect", default="", help="call：写操作 effect 声明")
    cd.add_argument("--json", action="store_true")
    gd = sub.add_parser("guide", help="新人指南：构建 / 校验 / 跑命令（docs/guide）")
    gd.add_argument("action", nargs="?", default="check",
                    choices=["build", "check", "run", "versions"])
    gd.add_argument("--full", action="store_true", help="run 时包含慢命令")
    gd.add_argument("--scope", choices=["repo", "cleanroom"], default="repo",
                    help="run 时读哪一册：repo=开发册，cleanroom=使用册")
    ex = sub.add_parser("expertise", help="决策内核（SPEC-300）：去平台化的路由/定级/判读/拦截")
    ex.add_argument("action", nargs="?", default="check",
                    choices=["check", "route", "authorize", "verdict", "guard", "refine",
                             "show", "projection-check", "admit"])
    ex.add_argument("text", nargs="*", help="route/guard 的用户原话 或 verdict 的命令名")
    ex.add_argument("--args", default="", help="authorize/verdict：真实 argv（空格分隔）")
    ex.add_argument("--code", type=int, default=0, help="verdict：退出码")
    ex.add_argument("--source", default="cli", choices=["cli", "boot"], help="verdict：归因段")
    ex.add_argument("--round", type=int, default=1, help="refine：当前轮次")
    ex.add_argument("--persona", default=None,
                    help="route：在指定门面的 scope 内路由（门面收窄，不改判据）")
    ex.add_argument("--write", action="store_true", help="check：渲染投影（SKILL.md）")
    ex.add_argument("--json", action="store_true")
    return ap


def subcommands() -> list[str]:
    """真实注册的子命令名（能力目录 C4 反查用）。

    用鸭子类型找 `_SubParsersAction`（它的 `choices` 就是 `{名字: parser}`），
    不去碰 `argparse._SubParsersAction` 这个私有名——它在 3.11 与 3.13 都存在，
    但私有名不是契约，`choices` 是。
    """
    for act in _build_parser()._actions:                 # noqa: SLF001
        choices = getattr(act, "choices", None)
        if isinstance(choices, dict):
            return sorted(choices)
    return []


def _pin_utf8_stdio() -> None:
    """把 stdout/stderr 钉到 UTF-8（errors=replace）。

    为什么：`brief` / `check` / `capabilities` 等子命令用 `ensure_ascii=False` 输出
    中文与事实原文，而**中文 Windows 的默认编码是 GBK**（Python 3.15 起 Windows 默认
    UTF-8，PEP 686；3.13/3.14 仍按 locale 编码）⇒ 输出里只要有一个 GBK 编不了的字符
    （U+FFFD 等替换字符最常见），`print` 就抛 `UnicodeEncodeError` 直接崩。

    实测（2026-12-01）：同一份代码在宿主 Python 3.14 绿、在 VM 的 Python 3.13.17 上
    `agent brief` 崩，`tests/test_facts_brief.py::test_brief_with_topic_returns_knownledge_pointers`
    随之红 ⇒ **同一份代码在两个 Python 版本上结论不同**，比"跑不过"更糟。

    手法与 allin-governance 的 `check_gate_drift.py` 一致：**由具体脚本自己 reconfigure
    stdio**，不动全局 `PYTHONIOENCODING`（那会连子进程一起改，旧测试按 cp1252 解码 UTF-8
    会崩在别处）。`errors="replace"` 保证再遇到编不了的字符也只是替换而非抛异常。
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):      # 非 TextIO（如被替换成二进制流）
            pass


def _normalize_expertise_args(argv: list[str]) -> list[str]:
    """把 expertise 的 `--args --write` 归一为 `--args=--write`（argparse 已知坑）。

    P2 实测缺陷：`agent expertise authorize cdp --args --write` 中 `--write` 是
    子命令自己的布尔选项，argparse 会把它当新选项而非 --args 的值，报
    "expected one argument"。只对 expertise 子命令的 --args 做局部归一，
    不动其它子命令的 argv 语义（避免全局副作用）。
    """
    if not argv or argv[0] != "expertise":
        return argv
    out: list[str] = []
    i = 0
    while i < len(argv):
        if argv[i] == "--args" and i + 1 < len(argv) and argv[i + 1].startswith("-"):
            out.append(f"--args={argv[i + 1]}")
            i += 2
            continue
        out.append(argv[i])
        i += 1
    return out


def main(argv: list[str] | None = None) -> int:
    _pin_utf8_stdio()
    ap = _build_parser()
    args = ap.parse_args(_normalize_expertise_args(argv if argv is not None else sys.argv[1:]))
    # 调用门：默认全权限，但需要授权（AGENT_GRANT / AGENT_GRANT_FILE），grant/deny 入账本
    from .authorization import require as _require_authorization
    _require_authorization(getattr(args, "cmd", None),
                           argv if argv is not None else sys.argv[1:])

    if not args.cmd:
        from .home import main as home_main
        return home_main(REPOS)

    if args.cmd == "tool":
        from .tool_bridge import run as tool_run
        return tool_run(args)

    if args.cmd == "ai":
        from .ai_bridge import run as ai_run
        return ai_run(args)

    if args.cmd == "check":
        from .check import run as check_run
        return check_run(REPOS, as_json=args.json)

    if args.cmd == "hosts":
        from .hosts import main as hosts_main
        return hosts_main(REPOS, ["--json"] if args.json else [])

    if args.cmd == "flow":
        from .flow import main as flow_main
        return flow_main(REPOS, (["--quick"] if args.quick else [])
                         + (["--no-fetch"] if args.no_fetch else [])
                         + (["--with-platform"] if args.with_platform else [])
                         + (["--json"] if args.json else []))

    if args.cmd == "task":
        from .tasks import main as task_main
        argv = []
        if args.root:
            argv += ["--root", args.root]
        if args.action == "open":
            argv += ["open", "--plan", args.plan or ""]
            if args.id:
                argv += ["--id", args.id]
        elif args.action == "status":
            argv += ["status", "--id", args.id or ""]
        elif args.action == "list":
            argv += ["list"]
        elif args.action == "acquire":
            argv += ["acquire", "--id", args.id or ""]
        elif args.action == "release":
            argv += ["release", "--id", args.id or "", "--lease", str(args.lease)]
        elif args.action == "start":
            argv += ["start", "--id", args.id or "", "--step", args.step or "",
                     "--lease", str(args.lease)]
        elif args.action == "finish":
            argv += ["finish", "--id", args.id or "", "--step", args.step or "",
                     "--lease", str(args.lease)]
            argv += ["--ok"] if args.ok else ["--fail"]
            if args.result:
                argv += ["--result", args.result]
            if args.reason:
                argv += ["--reason", args.reason]
        elif args.action == "reconcile":
            argv += ["reconcile", "--id", args.id or "", "--lease", str(args.lease),
                     "--decision", args.decision]
            if args.reason:
                argv += ["--reason", args.reason]
        argv += ["--json"] if args.json else []
        return task_main(argv)

    if args.cmd == "cdp":
        from .cdp import main as cdp_main
        return cdp_main([
            args.action,
            "--host", args.host,
            "--port", str(args.port),
            "--timeout", str(args.timeout),
            *(["--target-id", args.target_id] if args.target_id else []),
            *(["--method", args.method] if args.method else []),
            *(["--args-json", args.args_json] if args.args_json != "[]" else []),
            *(["--write"] if args.write else []),
            *(["--reason", args.reason] if args.reason else []),
            *(["--effect", args.effect] if args.effect else []),
            *(["--json"] if args.json else []),
        ])

    if args.cmd == "ledger":
        from .ledger import main as ledger_main
        return ledger_main(REPOS, args)

    if args.cmd == "rollout":
        from .rollout import main as rollout_main
        return rollout_main([
            "--config", args.config, args.action,
            *(["--rule", args.rule] if args.rule else []),
            *(["--new-divergence"] if args.new_divergence else []),
            "--void-rate", str(args.void_rate),
            *(["--ref-unavailable"] if args.ref_unavailable else []),
            *(["--json"] if args.json else []),
        ])

    if args.cmd == "audit":
        from .audit import main as audit_main
        return audit_main((["--trust", args.trust] if args.trust else []) +
                          (["--json"] if args.json else []) +
                          ["--limit", str(args.limit)] +
                          (["--record"] if args.record else []) +
                          (["--freshness-days", str(args.freshness_days)]
                           if args.freshness_days else []) +
                          (["--ca-review-days", str(args.ca_review_days)]
                           if args.ca_review_days else []) +
                          (["--legacy"] if getattr(args, "legacy", False) else []))

    if args.cmd == "guide":
        from . import guide as guide_mod
        return guide_mod.main([args.action]
                              + (["--full"] if args.full else [])
                              + ["--scope", args.scope])

    if args.cmd == "expertise":
        from . import expertise as ex
        from .expertise import engine
        act = args.action
        argv = args.args.split() if args.args else []
        try:
            if act == "check":
                return ex.check(as_json=args.json, write=args.write)
            if act == "projection-check":
                from .expertise import render as ex_render
                problems = ex_render.check_projection()
                if args.json:
                    print(json.dumps({"ok": not problems, "problems": problems},
                                     ensure_ascii=False))
                else:
                    print("[EXPERTISE] PROJECTION OK" if not problems
                          else "[EXPERTISE] PROJECTION FAIL\n  " + "\n  ".join(problems))
                return 1 if problems else 0
            if act == "show":
                d = ex.load()
                if args.json:
                    print(json.dumps(d, ensure_ascii=False, indent=2))
                else:
                    print(f"schema={d['schema']} version={d['version']} digest={ex.digest()}")
                return 0
            if act == "route":
                text = " ".join(args.text).strip()
                if not text:
                    print("[expertise] route 需要用户原话", file=sys.stderr)
                    return 2
                result = engine.route(text, persona=args.persona)
                print(json.dumps(result, ensure_ascii=False, indent=2) if args.json
                      else (f"NEED_CLARIFY: {result['question']}" if result["need_clarify"]
                            else f"{result['command']}  [{result['authorization']}]  {result['reason']}"))
                return 0
            if act == "admit":
                cmd = args.text[0].strip() if args.text else ""
                result = engine.admit_command(cmd, args=argv)
                if args.json:
                    print(json.dumps(result, ensure_ascii=False, indent=2))
                elif result["admitted"]:
                    print(f"ADMITTED: {result['command']} [{result['authorization']}]")
                else:
                    print(f"REJECTED ({result['reason']}): {result['detail']}")
                    print(f"  allowed: {', '.join(result['allowed_commands'])}")
                return 0 if result["admitted"] else 1
            if act == "authorize":
                cmd = " ".join(args.text).strip()
                if not cmd:
                    print("[expertise] authorize 需要命令名", file=sys.stderr)
                    return 2
                result = engine.authorize_command(cmd, args=argv)
                print(json.dumps(result, ensure_ascii=False, indent=2) if args.json
                      else f"{cmd}: {result['level']} (judged={result['judged']}, "
                           f"write={result['write_disk']}, external={result['external']})")
                return 0
            if act == "verdict":
                cmd = args.text[0].strip() if args.text else ""
                if not cmd:
                    print("[expertise] verdict 需要命令名（退出码用 --code）", file=sys.stderr)
                    return 2
                result = engine.verdict_of(cmd, args.code, source=args.source, args=argv)
                print(json.dumps(result, ensure_ascii=False, indent=2) if args.json
                      else f"{result['attribution']}: {result['state']} — {result['meaning']}")
                return 0
            if act == "guard":
                text = " ".join(args.text).strip()
                if not text:
                    print("[expertise] guard 需要用户原话", file=sys.stderr)
                    return 2
                result = engine.guard(text)
                print(json.dumps(result, ensure_ascii=False, indent=2) if args.json
                      else (f"HIT: {', '.join(h['id'] for h in result['hits'])} — 走 G5 四步"
                            if result["hit"] else "NO HIT"))
                return 0
            if act == "refine":
                result = engine.refine_state(args.round)
                print(json.dumps(result, ensure_ascii=False, indent=2) if args.json
                      else f"round={result['round']}/{result['max_rounds']} stop={result['stop']}")
                return 0
        except ex.ExpertiseError as exc:
            print(f"[EXPERTISE] {exc}", file=sys.stderr)
            return 2

    if args.cmd == "wiring":
        from .wiring import main as wiring_main
        return wiring_main(["--json"] if args.json else [])

    if args.cmd == "brief":
        from .brief import main as brief_main
        return brief_main((["--topic", args.topic] if args.topic else [])
                          + ["--budget", str(args.budget)]
                          + (["--json"] if args.json else []))

    if args.cmd == "facts":
        from .facts import main as facts_main
        return facts_main((["--json"] if args.json else [])
                          + (["--strict"] if args.strict else []))

    if args.cmd == "kb":
        from .kb import main as kb_main
        return kb_main([args.action, "--budget", str(args.budget)]
                       + (["--query", args.query] if args.query else [])
                       + (["--json"] if args.json else []))

    if args.cmd == "capabilities":
        from .capabilities import main as cap_main
        # 括号必须包住整个条件表达式：`A if c else [] + B` 的 `+` 只粘在 `[]` 上，
        # 于是 `--check` 一旦为真，`--group` / `--json` 全被丢掉（实测：分组探活仍跑 59 条）。
        return cap_main((["--check"] if args.check else [])
                        + (["--refresh-fingerprints"] if args.refresh_fingerprints else [])
                        + (["--group", args.group] if args.group else [])
                        + (["--json"] if args.json else []))

    if args.cmd == "status":
        from .chain import render, snapshot
        state = snapshot(REPOS / "govrule")
        print(json.dumps(state, ensure_ascii=False, indent=2) if args.json else render(state))
        return 0

    report = assemble(REPOS)

    if args.cmd == "doctor":
        import subprocess
        targets = [args.repo] if args.repo else list(MANAGED)
        rc_all = 0
        for name in targets:
            root = REPOS / name
            py = root / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
            exe = str(py) if py.is_file() else sys.executable
            proc = subprocess.run(
                [exe, "-m", "allin_governance", "venv", "check",
                 "--root", str(root)] + (["--json"] if args.json else []),
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            out = (proc.stdout or "") + (proc.stderr or "")
            if "No module named allin_governance" in out or "invalid choice: 'venv'" in out:
                probe = subprocess.run([exe, "-c", "import sys; print(sys.version.split()[0])"],
                                       capture_output=True, text=True, encoding="utf-8", errors="replace")
                pip = subprocess.run([exe, "-m", "pip", "--version"],
                                     capture_output=True, text=True, encoding="utf-8", errors="replace")
                ok = probe.returncode == 0
                print(f"== {name}: {'fallback' if ok else 'BROKEN'}（该仓无公共核，仅解释器/pip）"
                      f" python={(probe.stdout or '-').strip()} pip={'ok' if pip.returncode == 0 else 'MISSING'}")
                rc_all = rc_all or (0 if ok else 1)
                continue
            print(f"== {name} (exit {proc.returncode})")
            print(out.rstrip())
            rc_all = rc_all or proc.returncode
        return rc_all

    if args.cmd == "entry" and args.matrix:
        from . import entry as entry_mod
        from .roots import REPOS as _REPOS
        rows = entry_mod.matrix(_REPOS)
        print(f"{'仓':<18}{'可转派':<8}{'形态':<16}入口")
        ok = True
        for r in rows:
            if not r["ok"]:
                ok = False
                print(f"{r['repo']:<18}{'NO':<8}{r['kind']:<16}{r['reason']}")
                continue
            mark = "YES" if r["dispatchable"] else "no"
            print(f"{r['repo']:<18}{mark:<8}{r['kind']:<16}{r['entrypoint']}")
            if not r["dispatchable"]:
                print(f"{'':<18}{'':<8}{'':<16}└ {r['dispatch_reason']}")
            if r.get("portal"):
                p = r["portal"]
                print(f"{'':<18}{'':<8}{'':<16}└ 门户入口（{p['kind']}）：{p['path']}")
        return 0 if ok else 1

    if args.cmd == "entry" and args.run:
        from . import entry as entry_mod
        from .roots import REPOS as _REPOS
        if not args.repo:
            print("[entry] --run 需要 --repo 指定目标仓", file=sys.stderr)
            return 2
        return entry_mod.dispatch(args.repo, list(args.rest), _REPOS,
                                  dry_run=args.dry_run)

    if args.cmd == "entry" and args.list:
        for row in report["repos"]:
            state = "OK" if row["ok"] else "MISSING/INVALID"
            print(f"{row['repo']:<20} {state:<16} {(row.get('contract') or {}).get('entrypoint', '-')}")
        return 0 if report["ok"] else 1

    if args.cmd == "entry":
        row = next(r for r in report["repos"] if r["repo"] == args.repo)
        if not row["ok"]:
            print(f"CONTRACT FAIL: {args.repo} {row.get('reason') or row.get('problems')}", file=sys.stderr)
            return 2
        c = row["contract"]
        print(f"[{args.repo}] role={c.get('role', '-')} entry={c.get('entrypoint', '-')}")
        return 0

    for row in report["repos"]:
        if row["ok"]:
            print(f"OK   {row['repo']}: {row['contract']['role']}")
        else:
            print(f"FAIL {row['repo']}: {row.get('reason') or row.get('problems')}")
    if not report["ok"]:
        print(f"== agent verify: 契约版本 {report['contract_versions']}，存在不合规仓", file=sys.stderr)
        return 1
    print(f"== agent verify: {len(report['repos'])} 仓契约齐备（entry v{report['contract_versions']['entry']}）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
