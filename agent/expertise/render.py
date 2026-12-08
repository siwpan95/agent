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
    return path.read_text(encoding="utf-8") if path.is_file() else None


def render_all(data: dict | None = None) -> list[str]:
    """渲染所有投影，返回写出的相对路径列表。仅当内容变化才写。"""
    from . import load as _load, digest
    d = data or _load()
    out = REPOS / "agent" / SKILL_REL
    out.parent.mkdir(parents=True, exist_ok=True)
    content = render_skill(d)
    if _existing(out) != content:
        out.write_text(content, encoding="utf-8", newline="\n")
    return [str(SKILL_REL)]


def check_projection(data: dict | None = None) -> list[str]:
    """判投影漂移：SKILL.md 内容必须等于渲染结果。"""
    from . import load as _load
    d = data or _load()
    out = REPOS / "agent" / SKILL_REL
    actual = _existing(out)
    if actual is None:
        return [f"投影缺失：{SKILL_REL}（跑 agent expertise check --write）"]
    expected = render_skill(d)
    if actual != expected:
        return [f"投影漂移：{SKILL_REL} 与 expertise.yml 不一致（跑 --write）"]
    return []
