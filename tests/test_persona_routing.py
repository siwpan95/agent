"""门面收窄路由 + 按参数定级（2026-12-09 实测暴露的两处缺陷回归）。

缺陷 1：月账门面问"月账落了吗"，通用路由仍三选一反问——门面没收窄等于白搭。
缺陷 2：`ledger status`（只读）被判 L2，与 g21 假红同类——conditional 命令缺按参定级。
"""
from __future__ import annotations

import pytest

from agent import expertise as ex
from agent.expertise import engine, render


@pytest.fixture(scope="module")
def data():
    return ex.load()


def test_persona_narrows_ambiguity(data):
    wide = engine.route("本机月账落了吗，帮我读一下状态", data)
    narrow = engine.route("本机月账落了吗，帮我读一下状态", data, persona="ledger-keeper")
    assert wide["need_clarify"] is True
    assert narrow["need_clarify"] is False
    assert narrow["command"] == "ledger"


def test_persona_scope_is_respected(data):
    p = next(x for x in data["personas"] if x["id"] == "ledger-keeper")
    allowed = set(render._persona_scope(data, p))
    r = engine.route("把改动推送到远端并发布", data, persona="ledger-keeper")
    if not r["need_clarify"]:
        assert r["command"] in allowed


def test_unknown_persona_fails_loud(data):
    with pytest.raises(ex.ExpertiseError):
        engine.route("月账", data, persona="no-such-persona")


def test_conditional_command_needs_args(data):
    r = engine.route("月账", data, persona="ledger-keeper")
    assert r.get("needs_args") is True
    assert "status" in r.get("arg_options", [])


def test_arg_levels_split_read_from_write(data):
    assert engine.authorize_command("ledger", data, args=["status"])["level"] == "L0"
    assert engine.authorize_command("ledger", data, args=["tick"])["level"] == "L1"
    assert engine.authorize_command("ledger", data, args=["push"])["level"] == "L2"


def test_unknown_arg_stays_conservative(data):
    assert engine.authorize_command("ledger", data, args=["rm-rf"])["level"] == "L2"


def test_dispatch_prefix_strips_fixed_args():
    from agent import entry as E
    assert E._dispatch_prefix(["python", "-m", "agent", "status"]) == ["python", "-m", "agent"]
    assert E._dispatch_prefix(
        ["python", "-m", "govrule", "run", "--rules", "rules"]) == ["python", "-m", "govrule"]
    assert E._dispatch_prefix(["npm", "run", "check"]) == ["npm", "run", "check"]


def test_dispatch_with_args_uses_module_prefix(data=None):
    """有参数时走模块派发，不拼垃圾命令（dry-run 只打印）。"""
    from agent import entry as E
    from agent.roots import REPOS
    import io
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = E.dispatch("agent", ["ledger", "status"], REPOS, dry_run=True)
    assert rc == 0
    out = buf.getvalue()
    assert "ledger status" in out
    assert "status ledger status" not in out
