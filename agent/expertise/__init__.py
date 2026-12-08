"""决策内核（SPEC-300 / P0）：路由 · 授权 · 判读 · 拦截 · 自精炼的解释器。

纪律（与 agent 主仓一致）：
* 本包**不持有决策语义**——所有表内容在仓根 ``expertise.yml``（唯一手改真身）；
  本包只做确定性解释：加载、校验、查询、渲染。
* 本包**不重造能力**——路由目标必须真实存在于 ``capabilities.yml``（C4 反查）。
* 本包**不绑定模型**——模型经 ``ai_bridge.py`` 的 OpenAI 兼容接口可插拔接入。

去平台化：本包是纯 Python 标准库实现，``python -m agent expertise ...`` 无需
WorkBuddy 或任何 Agent 平台即可运行——这是「显式解决专家包依赖 WorkBuddy」的 B 侧。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from ..roots import REPOS

SCHEMA = "agent-expertise/v1"
EXPERTISE_FILE = "expertise.yml"
CAPS_FILE = "capabilities.yml"
KNOWN_SCHEMAS = {SCHEMA}


class ExpertiseError(Exception):
    """真身缺失 / 漂移 / schema 非法（fail-loud）。"""


def expertise_path() -> Path:
    return REPOS / "agent" / EXPERTISE_FILE


def _minimal_yaml(text: str) -> dict:
    """零依赖 YAML 子集解析（本仓已无第三方依赖，保持零依赖）。

    支持：顶层 key: value / key: / 列表项 ``- value`` / ``- {k: v, ...}`` /
    缩进映射 ``key:\n  nested: value`` / 行内 ``[...]`` 数组 / 带引号字符串。
    不支持复杂多行块标量——真身文件由本包自己维护，格式受限即可。
    """
    root: dict[str, Any] = {}
    stack: list[tuple[int, dict | list]] = [(-1, root)]
    # 预清洗：去注释/空行，保留 (indent, body)
    cleaned: list[tuple[int, str]] = []
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0].rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        cleaned.append((len(line) - len(line.lstrip(" ")), line.strip()))
    for idx, (indent, body) in enumerate(cleaned):
        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1] if stack else root
        if body.startswith("- "):
            item = body[2:].strip()
            if not isinstance(parent, list):
                raise ExpertiseError(f"列表项出现在非列表上下文（缩进 {indent}）：{body}")
            # `- id: x` 是块映射的列表项（后续缩进键值属于同一项）；
            # `- 纯文本` 才是标量。判定：item 含 ": " 且键不是 URL/路径形态。
            if _looks_like_mapping(item):
                m_item: dict = {}
                key, _, val = item.partition(":")
                m_item[key.strip()] = _scalar(val) if val.strip() else {}
                parent.append(m_item)
                stack.append((indent, m_item))
            else:
                parent.append(_scalar(item))
            continue
        if ":" not in body:
            raise ExpertiseError(f"无法解析行：{body}")
        key, _, val = body.partition(":")
        key = key.strip()
        val = val.strip()
        if val == "":
            # 前瞻：下一个非空行若更深缩进且是 `- ` → list，否则 dict
            nxt = cleaned[idx + 1] if idx + 1 < len(cleaned) else None
            is_list = bool(nxt and nxt[0] > indent and nxt[1].startswith("- "))
            child: dict | list = [] if is_list else {}
            stack.append((indent, child))
            if isinstance(parent, dict):
                parent[key] = child
            else:
                raise ExpertiseError(f"映射出现在非映射上下文：{body}")
        elif val.startswith("{") and val.endswith("}"):
            if isinstance(parent, dict):
                parent[key] = _inline_map(val)
            else:
                parent.append(_inline_map(val))
        elif val.startswith("[") and val.endswith("]"):
            parsed = _scalar(val)
            if isinstance(parent, dict):
                parent[key] = parsed
            else:
                parent.append(parsed)
        else:
            if isinstance(parent, dict):
                parent[key] = _scalar(val)
            else:
                parent.append(_scalar(val))
    return _normalize_lists(root)


def _looks_like_mapping(item: str) -> bool:
    """判断 `- ...` 列表项是否是块映射的起始（`- id: x`）而非标量。

    `.workbuddy/skills/x`、`http://a` 这类值虽含冒号但没有「键: 空格」形态，
    故要求冒号后紧跟空格或位于末尾，且键名是标识符。
    """
    key, sep, val = item.partition(":")
    if not sep or not key or not key.strip():
        return False
    if not all(ch.isalnum() or ch in "_-." for ch in key.strip()):
        return False
    return not val or val.startswith(" ")


def _scalar(token: str) -> Any:
    t = token.strip()
    if t.startswith("[") and t.endswith("]"):
        inner = t[1:-1].strip()
        if not inner:
            return []
        return [_scalar(x) for x in _split_commas(inner)]
    if t.startswith("{") and t.endswith("}"):
        return _inline_map(t)
    if len(t) >= 2 and t[0] == t[-1] and t[0] in ("'", '"'):
        return t[1:-1]
    if t in ("true", "True"):
        return True
    if t in ("false", "False"):
        return False
    if t in ("null", "~"):
        return None
    return t


def _split_commas(s: str) -> list[str]:
    out, buf, depth, quote = [], "", 0, ""
    for ch in s:
        if quote:
            buf += ch
            if ch == quote:
                quote = ""
            continue
        if ch in ("'", '"'):
            quote = ch
            buf += ch
        elif ch in "{[":
            depth += 1
            buf += ch
        elif ch in "}]":
            depth -= 1
            buf += ch
        elif ch == "," and depth == 0:
            out.append(buf.strip())
            buf = ""
        else:
            buf += ch
    if buf.strip():
        out.append(buf.strip())
    return out


def _inline_map(s: str) -> dict:
    inner = s.strip()[1:-1]
    out: dict[str, Any] = {}
    for pair in _split_commas(inner):
        k, _, v = pair.partition(":")
        if not k.strip():
            continue
        out[k.strip()] = _scalar(v) if v.strip() else ""
    return out


def _normalize_lists(node: Any) -> Any:
    """把「先挂 dict、后见 - 项」的空 dict 转成 list。"""
    if isinstance(node, dict):
        for k, v in list(node.items()):
            if isinstance(v, dict) and not v and k in _LIST_KEYS:
                node[k] = []
            else:
                node[k] = _normalize_lists(v)
    elif isinstance(node, list):
        node = [_normalize_lists(x) for x in node]
    return node


_LIST_KEYS = {
    "rules", "intents", "forbidden", "commands", "categories", "steps",
    "never_auto_confirm", "invariants", "forbidden_claims", "traps",
    "axes", "out_of_scope_rules", "providers", "discipline", "value",
}


def load(path: Path | None = None) -> dict:
    p = path or expertise_path()
    if not p.is_file():
        raise ExpertiseError(f"决策真身缺失：{p}（先恢复 expertise.yml）")
    text = p.read_text(encoding="utf-8")
    try:
        data = _minimal_yaml(text)
    except ExpertiseError:
        raise
    except Exception as exc:  # noqa: BLE001 - 解析器异常统一 fail-loud
        raise ExpertiseError(f"决策真身解析失败：{exc}") from None
    if data.get("schema") not in KNOWN_SCHEMAS:
        raise ExpertiseError(f"schema 非法：{data.get('schema')!r}（期望 {SCHEMA}）")
    return data


def digest(path: Path | None = None) -> str:
    p = path or expertise_path()
    if not p.is_file():
        raise ExpertiseError(f"决策真身缺失：{p}")
    return "sha256:" + hashlib.sha256(p.read_bytes()).hexdigest()


def _capability_ids() -> set[str]:
    """从 capabilities.yml 反查真实子命令（C4 反查，fail-closed）。"""
    caps = REPOS / "agent" / CAPS_FILE
    if not caps.is_file():
        raise ExpertiseError(f"能力目录缺失：{caps}")
    ids: set[str] = set()
    in_agent = False
    for raw in caps.read_text(encoding="utf-8").splitlines():
        line = raw.split(" #", 1)[0].rstrip()
        if line.startswith("  - id: ") or line.startswith("- id: "):
            ids.add(line.split("id:", 1)[1].strip())
        if line.strip() == "- id: agent":
            in_agent = True
        elif line.startswith("  - id: ") and in_agent:
            pass
    return ids


def _capability_ids_group(group: str = "agent") -> set[str]:
    """只取 capabilities.yml 中指定 group 的 id。"""
    caps = REPOS / "agent" / CAPS_FILE
    if not caps.is_file():
        raise ExpertiseError(f"能力目录缺失：{caps}")
    ids: set[str] = set()
    current = ""
    for raw in caps.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if stripped.startswith("- id: "):
            current = stripped.split("id:", 1)[1].strip()
            continue
        if stripped.startswith("- { id: ") or stripped.startswith("{ id: "):
            if current == group:
                ids.add(stripped.split("id:", 1)[1].split(",", 1)[0].strip())
    return ids


def validate(data: dict | None = None) -> list[str]:
    """返回问题列表；空列表 = 全绿。不抛异常（便于 check 汇总）。"""
    problems: list[str] = []
    d = data if data is not None else load()
    required = ["schema", "version", "routing", "authorization", "verdict",
                "readonly_whitelist", "highrisk", "refinement", "model_adapter"]
    for k in required:
        if k not in d:
            problems.append(f"缺顶级字段 {k!r}")

    routes = [x.get("command") for x in d.get("routing", {}).get("intents", [])]
    judged = [x.get("command") for x in d.get("verdict", {}).get("commands", [])]
    expected = set(routes)
    if len(routes) != len(expected):
        problems.append("routing.intents 有重复子命令")
    if set(judged) != expected:
        problems.append(
            f"routing 与 verdict 子命令集不一致："
            f"routing-only={sorted(expected - set(judged))}, "
            f"verdict-only={sorted(set(judged) - expected)}")

    caps = _capability_ids_group("agent")
    if caps:
        missing = sorted(expected - caps)
        if missing:
            problems.append(f"路由目标不在 capabilities.yml agent 组（C4 反查）：{missing}")

    wl = set(d.get("readonly_whitelist", {}).get("commands", []))
    if not wl <= expected:
        problems.append(f"只读白名单含未知命令：{sorted(wl - expected)}")

    # G4 白名单 7 项、g1/g3 20 条、G5 五类、§10 五步——逐条计数断言
    if len(wl) != 7:
        problems.append(f"只读白名单应为 7 项，实际 {len(wl)}")
    if len(routes) != 20:
        problems.append(f"意图路由应为 20 条，实际 {len(routes)}")
    if len(d.get("highrisk", {}).get("categories", [])) != 5:
        problems.append("高危分类应为 5 类")
    if [str(s.get("id")) for s in d.get("highrisk", {}).get("steps", [])] != ["1", "2", "3", "4"]:
        problems.append("高危四步 id 应为 1,2,3,4")
    if len(d.get("refinement", {}).get("steps", [])) != 5:
        problems.append("自精炼应为 5 步")
    if d.get("model_adapter", {}).get("protocol") != "OpenAI-compatible /v1/chat/completions":
        problems.append("model_adapter.protocol 必须是 OpenAI 兼容端点")

    # P3 门面：id 唯一、scope 命令真实存在、首包必须在场
    personas = d.get("personas", [])
    if not personas:
        problems.append("缺 personas（P3 要求至少一个专家门面）")
    else:
        ids = [p.get("id") for p in personas]
        if len(ids) != len(set(ids)):
            problems.append(f"personas id 重复：{ids}")
        if "four-repo-control" not in ids:
            problems.append("personas 必须含首包 four-repo-control")
        for p in personas:
            scope = p.get("scope", "all")
            if scope == "all":
                continue
            unknown = sorted(set(scope if isinstance(scope, list) else [scope]) - expected)
            if unknown:
                problems.append(f"persona {p.get('id')!r} 的 scope 含未知命令：{unknown}")
    return problems


def check(*, as_json: bool = False, write: bool = False) -> int:
    """`agent expertise check`：真身 schema + 交叉反查 + 投影漂移。"""
    try:
        data = load()
    except ExpertiseError as exc:
        print(f"[EXPERTISE] {exc}", file=sys_stderr())
        return 1
    problems = validate(data)
    # P1：本命令与 `agent check` 必须同一口径——真身合法但投影漂移同样是红。
    # 否则「同一结果两种归因」（g3 陷阱 3），比不查更坏。
    # --write 时先跳过投影检查（渲染本就是修漂移），渲染后再复验。
    from .render import check_projection
    if not write:
        try:
            problems += check_projection(data)
        except ExpertiseError as exc:
            problems.append(str(exc))
    if as_json:
        print(json.dumps({"ok": not problems, "digest": digest(),
                          "problems": problems}, ensure_ascii=False, indent=2))
    else:
        if problems:
            print("[EXPERTISE] FAIL")
            for p in problems:
                print(f"  - {p}")
        else:
            print(f"[EXPERTISE] OK  {digest()}  "
                  f"路由 {len(data['routing']['intents'])} 条 / "
                  f"白名单 {len(data['readonly_whitelist']['commands'])} 项 / "
                  f"高危 {len(data['highrisk']['categories'])} 类")
    if write and not problems:
        from .render import render_all
        written = render_all(data)
        if not as_json:
            for w in written:
                print(f"  rendered: {w}")
        # 渲染后复验：确认投影已与真身一致，否则报错不许静默通过
        post = check_projection(data)
        if post:
            problems += post
            if not as_json:
                print("[EXPERTISE] FAIL（渲染后仍漂移）", file=sys_stderr())
                for p in post:
                    print(f"  - {p}", file=sys_stderr())
    return 1 if problems else 0


def sys_stderr():
    import sys
    return sys.stderr
