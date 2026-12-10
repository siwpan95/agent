"""authorization —— 调用门：默认全权限，但每次调用必须显式授权。

口径（与 expert/tnt-allin/settings.json 一致）：
  * permissions.default = all        —— 不做逐能力白名单，能力本身不设限；
  * permissions.invocation = requires-authorization —— 没有本次授权就不执行；
  * audit：grant / deny 都写账本（AGENT_LEDGER，缺省 evidence/tnt-flow.jsonl）。

授权来源（二者其一，按优先级）：
  1. 环境变量 ``AGENT_GRANT``：逗号分隔的 scope（``*`` 表示全部，``entry`` 表示该子命令）；
  2. 文件 ``AGENT_GRANT_FILE``（JSON）：``{"scopes": ["entry"], "reason": "...", "expires": "2026-12-11"}``，
     过期即视为未授权。

退出码：0 放行；3 未授权（拒绝执行，绝不"先跑后报"）。
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
from pathlib import Path

DENY_CODE = 3


def _ledger() -> Path:
    raw = os.environ.get("AGENT_LEDGER")
    if raw:
        return Path(raw)
    return Path(__file__).resolve().parent.parent / "evidence" / "tnt-flow.jsonl"


def _emit(event: str, scope: str, ok: bool, why: str) -> None:
    try:
        from tntlang.ledger import emit  # 有 tnt-lang 就用它的九字段口径
        emit("tnt-recheck", verifier=f"agent:auth:{event}", digest="sha256:" +
             hashlib.sha256(f"{event}|{scope}|{why}".encode()).hexdigest(),
             ok=ok, why=why, subject=scope, ledger=_ledger())
        return
    except Exception:
        pass
    row = {"schema": "tnt/ledger/v1", "event": "tnt-recheck",
           "verifier": f"agent:auth:{event}",
           "digest": "sha256:" + hashlib.sha256(f"{event}|{scope}|{why}".encode()).hexdigest(),
           "ok": ok, "why": why, "subject": scope,
           "at": _dt.datetime.now().isoformat(timespec="seconds")}
    path = _ledger()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def granted_scopes() -> tuple[set[str], str]:
    """返回 (scopes, 来源说明)。文件来源过期即返回空集（fail closed）。"""
    raw = os.environ.get("AGENT_GRANT")
    if raw:
        return {item.strip() for item in raw.split(",") if item.strip()}, "env:AGENT_GRANT"
    path = os.environ.get("AGENT_GRANT_FILE")
    if not path or not Path(path).is_file():
        return set(), "none"
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return set(), f"file:{path}(unreadable)"
    expires = str(data.get("expires", "")).strip()
    if expires:
        try:
            if _dt.date.fromisoformat(expires) < _dt.date.today():
                return set(), f"file:{path}(expired {expires})"
        except ValueError:
            return set(), f"file:{path}(bad expires)"
    scopes = {str(item) for item in data.get("scopes", []) if str(item)}
    reason = str(data.get("reason", ""))[:120]
    return scopes, f"file:{path}({reason or 'no reason'})"


def require(scope: str | None, argv: list[str] | None = None) -> None:
    """未授权即拒绝。scope 为空（如 --help/--version）时直接放行。"""
    if not scope:
        return
    scopes, source = granted_scopes()
    detail = f"scope={scope} source={source} argv={' '.join(argv or [])[:160]}"
    if "*" in scopes or scope in scopes:
        _emit("grant", scope, True, detail)
        return
    _emit("deny", scope, False, detail)
    print(
        "⛔ 未授权调用：tnt-allin 平台管理者默认拥有全部权限，但需要授权才能执行。\n"
        f"   本次范围：{scope}\n"
        "   授权方式（二选一）：\n"
        f"     export AGENT_GRANT={scope}        # 会话内一次性授权\n"
        "     export AGENT_GRANT_FILE=<json>     # {\"scopes\": [\"%s\"], \"reason\": \"…\", \"expires\": \"YYYY-MM-DD\"}\n"
        "   授权与拒绝都会写入 evidence/tnt-flow.jsonl（可复算）。" % scope,
        file=__import__("sys").stderr)
    raise SystemExit(DENY_CODE)
