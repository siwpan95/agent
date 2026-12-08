"""投影渲染器（SPEC-300 / P0）：expertise.yml → 标准 SKILL.md。

标准来源：agentskills.io/specification V1.0（AAIF 中立标准）。
本机实证：ai-dacao-archive/ima/ima_skill/SKILL.md 的 frontmatter + metadata 扩展位。

纪律：SKILL.md 是**渲染产物**，禁止手改；改决策语义只改 expertise.yml，
再跑 `agent expertise check --write`。`--check` 判漂移即 fail-loud。
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from ..roots import REPOS
from . import ExpertiseError

SKILL_REL = Path("expert") / "skill" / "SKILL.md"
CARD_REL = Path("expert") / "four-repo-control" / "agents" / "four-repo-control.md"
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
    if actual is not None and actual.replace("\r\n", "\n") != expected:
        lines = actual.replace("\r\n", "\n").splitlines()
        nl = "\r\n" if "\r\n" in actual else "\n"
        card.write_text("\n".join(expected.splitlines()) + nl, encoding="utf-8", newline="")
        written.append(str(CARD_REL))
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
    return problems
