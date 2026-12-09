"""投影渲染器（SPEC-300 / P0）：expertise.yml → 标准 SKILL.md。

标准来源：agentskills.io/specification V1.0（AAIF 中立标准）。
本机实证：ai-dacao-archive/ima/ima_skill/SKILL.md 的 frontmatter + metadata 扩展位。

纪律：SKILL.md 是**渲染产物**，禁止手改；改决策语义只改 expertise.yml，
再跑 `agent expertise check --write`。`--check` 判漂移即 fail-loud。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from ..roots import REPOS
from . import ExpertiseError

SKILL_REL = Path("expert") / "skill" / "SKILL.md"
#: Team 型主理人包名与主理人标识。
#: 依据 platform 的 team-spec 与官方 team 包实测（code-review-team）：
#:   - `agentName` 形如 `{team}-team-lead`，且与 settings.json 的 agent、主理人 md 的 name 三处一致；
#:   - 主理人 md 文件名必须带专家团前缀，不能叫通用的 team-lead.md。
#: 2026-12-09 由 `four-repo-control` 改为 `four-repo-control-team-lead`（升 Team 型）。
#: ⚠ 已安装的旧包需重装一次（包名/agentName 变更）。
LEAD_PACKAGE = "four-repo-control"
#: personas 里的主理人 id（内核路由用，与平台 agent 名可以不同）
LEAD_PERSONA = "four-repo-control"
LEAD_AGENT = "four-repo-control-team-lead"
CARD_REL = Path("expert") / LEAD_PACKAGE / "agents" / f"{LEAD_AGENT}.md"
MARKER_BEGIN = "<!-- EXPERTISE:BEGIN"
MARKER_END = "<!-- EXPERTISE:END -->"


def render_card_segment(data: dict) -> str:
    """生成主卡的可渲染决策段（WorkBuddy 专有界面段保留手写，不在此列）。

    只投影 expertise.yml 有真身的段落：授权三级 / 五步 / L1 白名单 / 输出契约 /
    高危 L2+L3 / 停止条件 / 自精炼 §10。§0 启动自证、§1 身份、§2 擅长、
    §4 数据获取引用写法、§8 治理边界、§11 回写映射是平台界面或仓库事实，
    无 yml 真身 → 保留手写，不进投影。
    """
    levels = data.get("authorization", {}).get("levels", {})
    forbidden = data.get("authorization", {}).get("forbidden", [])
    wl = data.get("readonly_whitelist", {}).get("commands", [])
    steps = data.get("highrisk", {}).get("steps", [])
    never = data.get("highrisk", {}).get("never_auto_confirm", [])
    traps = data.get("verdict", {}).get("traps", [])
    ref = data.get("refinement", {})
    oc = data.get("output_contract", {})
    lb = data.get("l1_writeback", {})
    lines = [
        MARKER_BEGIN + " · 本段由 `python -m agent expertise check --write` 从 expertise.yml 渲染，禁止手改",
        "> 决策语义唯一真身在 `<REPOS_ROOT>/agent/expertise.yml`；改这里会被 `--check` 判红（exit 1）。",
        "> 本段是 WorkBuddy 侧的**决策投影**；无平台环境请直接用 `python -m agent expertise`。",
        "> 平台界面段（启动自证/身份/擅长/引用写法/治理边界/回写映射）不在此列，保留手写。",
        "",
        "### 授权三级（判意图后先定级，不许越级）",
        "",
    ]
    for k in ("L0", "L1", "L2", "L3"):
        if k in levels:
            lines.append(f"- **{k}**：{levels[k]}")
    lines += ["", "### 五步工作法（五步不许跳；第 3 步失败即停）", ""]
    lines += [
        "1. **路由**：`agent expertise route \"<用户原话>\" --json`（G1 意图→命令）。",
        "2. **定级**：`agent expertise authorize <命令> --args <argv> --json`（L0/L1/L2/L3）。",
        "3. **自证**：跑 boot.py 打印 INTERPRETER / REPOS_ROOT / DATA_ROOT 三行，未打印不判。",
        "4. **执行 + 判读**：L0 直跑；L1 记前态→diff→复跑判据；L2 走 G5；判读以退出码为唯一结论。",
        "5. **回传**：结论 / 证据 / 解读 / 未验证 四段，缺一段不算回传。",
        "",
        "### L1 本地回写白名单（可直接跑，7 项）",
        "",
    ]
    lines += [f"- `{c}`" for c in wl]
    lines += ["", "L1 回写面（每条必须回传前后 diff + 复跑判据）：", ""]
    lines += ["| 面 | 命令 | 复跑判据 |", "|---|---|---|"]
    for row in lb.get("rows", []):
        lines.append(f"| {row.get('surface')} | `{row.get('command')}` | `{row.get('recheck')}` |")
    lines += ["", "确定性查表（按需 Read）：", ""]
    lines += ["| 表 | 何时读 |", "|---|---|"]
    for t in lb.get("reference_tables", []):
        lines.append(f"| `{t.get('path')}` | {t.get('when')} |")
    lines += [
        "",
        "### 输出契约（四段式，缺一段不算回传）",
        "",
        "```text",
    ]
    lines += oc.get("four_parts", [])
    lines += [
        "```",
        "",
    ]
    # 四值交接语言（2026-12-09 全哥口径：覆盖整个体系，不只 govrule 自己的输出）。
    # 不渲染进主卡 = agent 实际回传不会带首行，等于只写在真身里没人用。
    if oc.get("verdict_line"):
        lines += ["**" + str(oc["verdict_line"]) + "**", ""]
        values = oc.get("verdict_values") or {}
        if values:
            lines += ["| 值 | 含义 |", "|---|---|"]
            lines += [f"| `{key}` | {val} |" for key, val in values.items()]
            lines += [""]
        if oc.get("verdict_rule"):
            lines += [str(oc["verdict_rule"]), ""]
    # 证据口径：tnt token（内容寻址）+ in-toto 边界（摘要≠判断）。
    if oc.get("evidence_ref"):
        lines += [f"**证据引用**：{oc['evidence_ref']}", ""]
    if oc.get("evidence_limit"):
        lines += [f"**证据边界**：{oc['evidence_limit']}", ""]
    lines += [
        oc.get("five_items", ""),
        "",
        "禁用表述：" + "、".join(oc.get("banned_phrases", [])) + "。" + oc.get("rule", ""),
        "",
        "### 判读三处陷阱（写死，不许放宽）",
        "",
    ]
    lines += [f"{i + 1}. {t}" for i, t in enumerate(traps)]
    lines += ["", "### 高危拦截（L2）与 L3 禁止清单", ""]
    lines += [f"明确归 L2 的命令：{data.get('l2_commands', '')}", ""]
    lines += [data.get("highrisk_assist", ""), ""]
    lines += [f"{s.get('id')}. **{s.get('name')}** — {s.get('action')}" for s in steps]
    lines += ["", "不构成逐项确认的答复：" + "、".join(f"「{x}」" for x in never), ""]
    lines += ["L3 禁止（无授权一律不做，也不提议）：", ""]
    lines += [f"- {x}" for x in forbidden]
    lines += [
        "",
        "### 停止条件",
        "",
        "| 档 | 条件 | 动作 |",
        "|---|---|---|",
        "| 红 | boot exit 10–13；判据 exit 1 且确认为判据红 | 停，贴证据与安装指引，不重试同类命令 |",
        "| 黄 | gap 边、已知外部红、待取证项 | 继续只读取证，标黄并说明为何不能升绿 |",
        "| 停 | L2 未逐项确认；归属歧义；两种归因并存；自精炼超预算 | 停，贴编号清单或反问句，等答复 |",
        "",
        data.get("stop_escalation", ""),
        "",
        "### 有界自精炼闭环（§10）",
        "",
        f"- 性质：{ref.get('nature', '')}",
        f"- 触发：{ref.get('trigger', '')}",
        f"- 步骤：{' → '.join(ref.get('steps', []))}",
        f"- 预算：最多 {ref.get('budget', {}).get('max_rounds')} 轮；"
        f"同一命令连续 {ref.get('budget', {}).get('stop_if_same_command_rounds')} 轮不转绿即停；"
        f"累计改动超过 {ref.get('budget', {}).get('stop_if_files_changed')} 文件即停。",
        "- 不变条件：" + "；".join(ref.get("invariants", [])),
        "- 禁止自称：" + " / ".join(ref.get("forbidden_claims", [])),
        "",
        "硬护栏：" + " ".join(f"- {g}" for g in data.get("refine_guardrails", [])),
        MARKER_END,
    ]
    return "\n".join(lines)


def render_skill(data: dict) -> str:
    """生成符合 agentskills.io V1.0 的 SKILL.md（纯文本，无平台专有字段）。"""
    version = data.get("version", "?")
    model = data.get("model_adapter", {}).get("protocol", "")
    routes = data.get("routing", {}).get("intents", [])
    wl = data.get("readonly_whitelist", {}).get("commands", [])
    levels = data.get("authorization", {}).get("levels", {})
    traps = data.get("verdict", {}).get("traps", [])
    steps = data.get("highrisk", {}).get("steps", [])
    digest_src = hashlib.sha256(
        "\n".join(f"{r.get('command')}:{r.get('intent')}" for r in routes).encode("utf-8")
    ).hexdigest()[:12]

    desc = (
        "跨平台的 agent 五仓控制面决策入口：把自然语言意图路由到 agent CLI 子命令，"
        "按退出码报红绿，本地幂等回写，逐项拦截高危动作。当用户提到 agent 总控、"
        "五仓/七仓、接线、退出码判读、月账、能力探活、审计链、任务编排、掌权状态机，"
        "或任何需要「这句话该跑哪条 agent 命令 / 这条命令算绿还是红」的判断时使用。"
        "不适用于 allin 工作区治理检查（那是治理 skill 的职责）。"
    )
    lines = [
        "---",
        "name: agent-expertise",
        f"description: {desc}",
        "license: MIT-0",
        "metadata:",
        f"  version: \"{version}\"",
        "  generated_by: agent expertise check --write",
        "  source: expertise.yml",
        f"  routing_digest: sha256:{digest_src}",
        "  kernel: python -m agent expertise",
        f"  model_protocol: \"{model}\"",
        "---",
        "",
        "# agent 五仓控制面（决策内核）",
        "",
        "> **本文件是渲染产物，禁止手改。** 改决策语义只改 `<REPOS_ROOT>/agent/expertise.yml`，",
        "> 再跑 `python -m agent expertise check --write`。手改会被 `--check` 判红（exit 1）。",
        "",
        "## 启动契约（任何取证之前必做）",
        "",
        "1. 先确认内核可用：`python -m agent expertise check`（应输出 OK 与 sha256）。",
        "2. 决策一律走 `python -m agent expertise route/authorize/verdict/guard`，",
        "   **不要在提示词里凭记忆判**——真身在 `expertise.yml`，表会随版本变。",
        "3. 执行仍走 `python -m agent <子命令>`；退出码是唯一结论来源。",
        "",
        "## 五步工作法",
        "",
        "1. **路由**：`agent expertise route \"<用户原话>\" --json` → 得命令 + 授权级。",
        "2. **定级**：`agent expertise authorize <命令> --args <argv> --json`。",
        "3. **自证**：跑 `python -m agent <命令>` 前先确认解释器与仓根（boot 三行）。",
        "4. **执行 + 判读**：`agent expertise verdict <命令> <退出码> --json`。",
        "5. **回传**：结论 / 证据 / 解读 / 未验证 四段，缺一段不算回传。",
        "",
        "## 授权三级",
        "",
    ]
    for k in ("L0", "L1", "L2", "L3"):
        if k in levels:
            lines.append(f"- **{k}**：{levels[k]}")
    lines += ["", "## 只读白名单（可直接跑，7 项）", ""]
    lines += [f"- `{c}`" for c in wl]
    lines += ["", "## 判读三处陷阱（写死，不许放宽）", ""]
    lines += [f"{i + 1}. {t}" for i, t in enumerate(traps)]
    lines += ["", "## 高危四步（命中即停，逐项确认）", ""]
    lines += [f"{s.get('id')}. **{s.get('name')}** — {s.get('action')}" for s in steps]
    lines += [
        "",
        "## 边界",
        "",
        "- 本 skill 只承载**流程知识**；仓根解析、解释器、授权闸门、判据归因由 agent 内核管。",
        "- 换平台不换内核：任何兼容 Agent Skills V1.0 的客户端加载本文件后，",
        "  都通过 `python -m agent expertise` 调动同一份决策，不复制逻辑到提示词。",
        "- 模型可插拔：默认自研小水管，可换 OpenAI 兼容端点真大模型；采纳权永远在用户。",
        "",
    ]
    return "\n".join(lines)


def _existing(path: Path) -> str | None:
    return path.read_text(encoding="utf-8", newline="") if path.is_file() else None


def _marker_indexes(lines: list[str]) -> tuple[int, int] | None:
    """照抄 refresh-gov-block.py：marker 必须各恰好一次且顺序正确，否则 fail-loud。"""
    starts = [i for i, ln in enumerate(lines) if ln.strip().startswith(MARKER_BEGIN)]
    stops = [i for i, ln in enumerate(lines) if ln.strip().startswith(MARKER_END)]
    if len(starts) != 1 or len(stops) != 1 or stops[0] < starts[0]:
        return None
    return starts[0], stops[0]


def _card_expected(data: dict, actual_text: str | None) -> tuple[str, str]:
    """返回 (投影段正文, 完整期望文本)。按实际文件的 marker 行样式渲染。"""
    segment = render_card_segment(data)
    if actual_text is None:
        return segment, segment
    lines = actual_text.replace("\r\n", "\n").splitlines()
    idx = _marker_indexes(lines)
    if idx is None:
        raise ExpertiseError(
            f"主卡 marker 配对非法：需恰好一个 {MARKER_BEGIN} 与一个 {MARKER_END} 且顺序正确")
    start, stop = idx
    rebuilt = "\n".join(lines[:start] + segment.splitlines() + lines[stop + 1:])
    # 保留原文件尾部换行习惯，避免纯 EOL 差异被误判为漂移
    if actual_text and actual_text.endswith(("\n", "\r")):
        rebuilt += "\n"
    return segment, rebuilt


def _persona_scope(data: dict, persona: dict) -> list[str]:
    """门面可见的命令集合。scope=all 时取 routing 全量；否则只取列出的（须为真实命令）。"""
    all_cmds = [r["command"] for r in data.get("routing", {}).get("intents", [])]
    scope = persona.get("scope", "all")
    if scope == "all":
        return all_cmds
    want = set(scope if isinstance(scope, list) else [scope])
    unknown = sorted(want - set(all_cmds))
    if unknown:
        raise ExpertiseError(f"persona {persona.get('id')!r} 的 scope 含未知命令：{unknown}")
    return [c for c in all_cmds if c in want]


def render_persona_card(data: dict, persona: dict) -> str:
    """生成某个门面的主卡（决策段来自同一真身，只投影 scope 内的路由）。"""
    pid = persona["id"]
    scope = _persona_scope(data, persona)
    levels = data.get("authorization", {}).get("levels", {})
    forbidden = data.get("authorization", {}).get("forbidden", [])
    wl = [c for c in data.get("readonly_whitelist", {}).get("commands", []) if c in scope]
    traps = data.get("verdict", {}).get("traps", [])
    steps = data.get("highrisk", {}).get("steps", [])
    never = data.get("highrisk", {}).get("never_auto_confirm", [])
    lines = [
        "---",
        f"name: {pid}",
        f"description: {persona.get('focus', '')}（决策语义由 agent 内核派生，禁止手改本卡决策段）",
        f"displayName:",
        f"  zh: \"{persona.get('display_zh', pid)}\"",
        f"  en: \"{persona.get('display_en', pid)}\"",
        # profession 是 agent-md-spec 的必填字段（团队成员的职业头衔）；
        # 此前只写 displayName，平台校验虽未报错，但成员在团队里没有身份头衔。
        f"profession:",
        f"  zh: \"{persona.get('profession_zh') or persona.get('display_zh', pid)}\"",
        f"  en: \"{persona.get('profession_en') or persona.get('display_en', pid)}\"",
        f"maxTurns: {persona.get('max_turns', 40)}",
        "---",
        "",
        f"# {persona.get('display_zh', pid)}",
        "",
        "## 0. 本卡是渲染产物",
        "",
        "> 决策语义唯一真身：`<REPOS_ROOT>/agent/expertise.yml`。",
        "> 本卡由 `python -m agent expertise check --write` 生成，**手改会被 `--check` 判红**。",
        "> 无 WorkBuddy 环境时直接用 `python -m agent expertise <子命令>`，能力完全一致。",
        "",
        "## 1. 职责面",
        "",
        f"- **定位**：{persona.get('focus', '')}",
        f"- **可见命令**（{len(scope)} 条）：{', '.join(f'`{c}`' for c in scope)}",
        f"- **默认开场**：{persona.get('default_prompt', '')}",
        # team-spec 明文要求：「分析完成后必须通过 SendMessage 将结果回传给主理人」，
        # 且 Prompt 中须明确写出。不写这句，成员会直接对用户答，等于绕过主控汇编。
        f"- **回传**：完成后**必须**用 SendMessage 把结论回传给主理人 `four-repo-control`；"
        f"不直接对用户作答，不代替主控做编队与授权决定。",
        "",
        MARKER_BEGIN + " · 本段由 expertise.yml 渲染，禁止手改",
        "",
        "### 授权三级",
        "",
    ]
    for k in ("L0", "L1", "L2", "L3"):
        if k in levels:
            lines.append(f"- **{k}**：{levels[k]}")
    lines += ["", "### 只读白名单（本门面可见部分）", ""]
    lines += [f"- `{c}`" for c in wl] or ["- （本门面无只读项）"]
    lines += ["", "### 判读三处陷阱", ""]
    lines += [f"{i + 1}. {t}" for i, t in enumerate(traps)]
    lines += ["", "### 高危四步", ""]
    lines += [f"{s.get('id')}. **{s.get('name')}** — {s.get('action')}" for s in steps]
    lines += ["", "不构成逐项确认：" + "、".join(f"「{x}」" for x in never), ""]
    lines += ["### L3 禁止（本门面同样适用）", ""]
    lines += [f"- {x}" for x in forbidden]
    lines += [
        "",
        "## 2. 与全控门面的关系",
        "",
        f"- 本门面是全控门面（`four-repo-control`）的子集视图，**共享同一份 expertise.yml**。",
        "- 门面只决定暴露范围与人设，不复制任何判据；改判据只改真身。",
        "- 门面之间不共享会话状态；同一命令的授权级在所有门面一致（同源同表）。",
        MARKER_END,
        "",
    ]
    return "\n".join(lines)


def render_persona_manifest(data: dict, persona: dict) -> str:
    """生成门面的 plugin.json（可被 WorkBuddy 安装）。"""
    pid = persona["id"]
    return json.dumps({
        "name": pid,
        "expertType": "agent",
        "version": data.get("version", "1.0.0"),
        "description": persona.get("focus", ""),
        "author": {"name": "siwpan", "email": "siwpan@users.noreply.gitee.com"},
        "agents": [f"./agents/{pid}.md"],
        "agentName": pid,
        "displayName": {"en": persona.get("display_en", pid),
                        "zh": persona.get("display_zh", pid)},
        "profession": {"en": persona.get("display_en", pid),
                       "zh": persona.get("display_zh", pid)},
        # 平台建议 displayDescription 40–50 字（实测：过短/过长都 warning）。
        "displayDescription": {
            "zh": (persona.get("focus", "") + "；判据与授权由 agent 内核派生")[:50],
            "en": (f"{persona.get('display_en', pid)}: {persona.get('focus', '')}")[:80],
        },
        # 不声明 avatar：派生门面不复制首包的头像资产；平台校验器允许缺省
        # （只有声明了 avatar 才查文件是否存在）。需要头像时再单独放。
        "categoryId": persona.get("category", "02-Engineering"),
        "defaultInitPrompt": {"zh": persona.get("default_prompt", ""),
                              "en": persona.get("default_prompt", "")},
        "plugin": pid,
        # 平台校验器硬要求：tags 恰好 3 个、quickPrompts 恰好 3 个。
        "tags": [
            {"en": "Agent Kernel", "zh": "决策内核"},
            {"en": persona.get("display_en", pid), "zh": persona.get("display_zh", pid)},
            {"en": "Governance", "zh": "治理"},
        ],
        "quickPrompts": [
            {"zh": persona.get("default_prompt", ""),
             "en": persona.get("default_prompt", "")},
            {"zh": f"{persona.get('display_zh', pid)}：现在这仓的判据是绿还是红？给证据。",
             "en": "Is the repo green or red right now? Show evidence."},
            {"zh": "这一步需要我逐项确认吗？如果要，把编号清单列出来。",
             "en": "Does this need item-by-item confirmation? List the numbered items."},
        ],
    }, ensure_ascii=False, indent=2) + "\n"


def render_persona_readme(data: dict, persona: dict) -> str:
    """门面包的 README（平台建议项，也给人看安装/边界/复跑口径）。"""
    pid = persona["id"]
    scope = _persona_scope(data, persona)
    return "\n".join([
        f"# {persona.get('display_zh', pid)}（{pid}）",
        "",
        f"> {persona.get('focus', '')}",
        "",
        "## 这个包是什么",
        "",
        "同一 `agent` 内核派生的**专家门面**：决策语义（路由/授权/判读/拦截）全部来自",
        f"`<REPOS_ROOT>/agent/expertise.yml`，本包只有人设、触发面与可见命令子集（{len(scope)} 条）。",
        "",
        "## 安装",
        "",
        "```bash",
        "python expert/install.py --package expert/ledger-keeper",
        "```",
        "",
        "## 无平台也能用",
        "",
        "```bash",
        "python -m agent expertise check          # 真身与投影一致",
        "python -m agent expertise route \"<原话>\" --json",
        "python -m agent entry --matrix            # 五仓统一入口",
        "```",
        "",
        "## 边界",
        "",
        "- 本卡的决策段是**渲染产物**，手改会被 `agent expertise check` 判红。",
        "- 改判据只改 `expertise.yml`，再 `--write`，本包随之更新。",
        "- 门面共享同一内核，不复制任何判据；门面之间授权级一致。",
        "",
    ])


def render_persona_package(data: dict, persona: dict) -> dict[str, str]:
    """返回 {相对路径: 内容}，供 render_all 与门禁复用。"""
    pid = persona["id"]
    base = Path("expert") / pid
    return {
        str(base / ".codebuddy-plugin" / "plugin.json"): render_persona_manifest(data, persona),
        str(base / "agents" / f"{pid}.md"): render_persona_card(data, persona),
        str(base / "README.md"): render_persona_readme(data, persona),
    }


def render_all(data: dict | None = None) -> list[str]:
    """渲染所有投影，返回写出的相对路径列表。仅当内容变化才写。"""
    from . import load as _load
    d = data or _load()
    written: list[str] = []

    skill = REPOS / "agent" / SKILL_REL
    content = render_skill(d)
    if _existing(skill) != content:
        skill.parent.mkdir(parents=True, exist_ok=True)
        skill.write_text(content, encoding="utf-8", newline="\n")
        written.append(str(SKILL_REL))

    card = REPOS / "agent" / CARD_REL
    actual = _existing(card)
    _seg, expected = _card_expected(d, actual)
    # 换行必须固定 LF（2026-12-09）：
    #   原实现是 `nl = "\r\n" if "\r\n" in actual else "\n"`——**跟着现状走**，
    #   于是 CRLF 的文件永远修不成 LF。而 tnt 的 token 承诺「从 source 解引用得到的
    #   字节与摘要逐字节一致」，工作区 CRLF / git 内 LF 会让 digest 对不上。
    #   同时把「现状含 CRLF」也算作需要重写：否则内容相同就跳过，换行永远不被修正。
    needs_write = actual is not None and (
        actual.replace("\r\n", "\n") != expected or "\r\n" in actual)
    if needs_write:
        card.write_text("\n".join(expected.splitlines()) + "\n",
                        encoding="utf-8", newline="\n")
        written.append(str(CARD_REL))

    # 团队包内成员卡（2026-12-09）：把非主理人 persona 的**同一份**渲染结果也写到
    # 主包 agents/ 下，让 four-repo-control 成为 Team 型（settings.json + 多成员）。
    # 与独立门面包内容完全一致（同源渲染），所以不是"两份真相"，只是同一投影的两种投放位置。
    team_agents = REPOS / "agent" / "expert" / LEAD_PACKAGE / "agents"
    for persona in d.get("personas", []):
        pid = persona.get("id")
        if pid == LEAD_PERSONA:
            continue
        path = team_agents / f"{pid}.md"
        content = render_persona_card(d, persona)
        if _existing(path) != content:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8", newline="\n")
            written.append(str(path.relative_to(REPOS / "agent")))

    # 门面包（除首包 four-repo-control 外——它的主卡是手写平台段 + 投影段混合体）
    for persona in d.get("personas", []):
        if persona.get("id") == LEAD_PERSONA:
            continue
        for rel, content in render_persona_package(d, persona).items():
            path = REPOS / "agent" / rel
            if _existing(path) != content:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8", newline="\n")
                written.append(rel)
    return written


def check_projection(data: dict | None = None) -> list[str]:
    """判两处投影漂移：SKILL.md 全文 + 主卡 EXPERTISE 段。"""
    from . import load as _load
    d = data or _load()
    problems: list[str] = []

    skill = REPOS / "agent" / SKILL_REL
    actual = _existing(skill)
    if actual is None:
        problems.append(f"投影缺失：{SKILL_REL}（跑 agent expertise check --write）")
    elif actual.replace("\r\n", "\n") != render_skill(d):
        problems.append(f"投影漂移：{SKILL_REL} 与 expertise.yml 不一致（跑 --write）")

    card = REPOS / "agent" / CARD_REL
    actual_card = _existing(card)
    if actual_card is None:
        problems.append(f"主卡缺失：{CARD_REL}")
    else:
        try:
            _seg, expected = _card_expected(d, actual_card)
            if actual_card.replace("\r\n", "\n") != expected:
                problems.append(
                    f"主卡投影漂移：{CARD_REL} 的 EXPERTISE 段与 expertise.yml 不一致（跑 --write）")
        except ExpertiseError as exc:
            problems.append(str(exc))

    # 门面包对账：每个非首包 persona 的两个产物都必须与渲染结果一致
    for persona in d.get("personas", []):
        if persona.get("id") == "four-repo-control":
            continue
        pid = persona.get("id")
        try:
            package = render_persona_package(d, persona)
        except ExpertiseError as exc:
            problems.append(str(exc))
            continue
        for rel, expected_body in package.items():
            actual_body = _existing(REPOS / "agent" / rel)
            if actual_body is None:
                problems.append(f"门面包缺失：{rel}（跑 agent expertise check --write）")
            elif actual_body.replace("\r\n", "\n") != expected_body:
                problems.append(f"门面包漂移：{rel}（persona={pid}，跑 --write）")

        # 团队包内的成员卡：与独立包**同源渲染**，所以也必须逐字节一致。
        # 2026-12-09 补：此前只对账独立包，团队包里的成员卡手改不会被发现 ——
        # 而团队包才是团队运行时真正加载的那份，被改坏了后果更直接。
        team_rel = Path("expert") / LEAD_PACKAGE / "agents" / f"{pid}.md"
        team_expected = render_persona_card(d, persona)
        team_actual = _existing(REPOS / "agent" / team_rel)
        if team_actual is None:
            problems.append(f"团队成员卡缺失：{team_rel}（跑 --write）")
        elif team_actual.replace("\r\n", "\n") != team_expected:
            problems.append(f"团队成员卡漂移：{team_rel}（persona={pid}，跑 --write）")
    return problems
