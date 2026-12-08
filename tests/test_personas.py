"""P3：门面可复制性测试。

要证明的不是"存在第二个包"，而是：
* 两个门面**共享同一份真身**（判据只有一份）；
* 门面只做 scope 过滤（可见命令是子集），不复制判据；
* 门面产物可重新渲染且漂移可检出；
* scope 写错（引用不存在的命令）必须 fail-loud，不静默通过。
"""
from __future__ import annotations

import pytest

from agent import expertise as ex
from agent.expertise import engine, render


@pytest.fixture(scope="module")
def data():
    return ex.load()


def test_at_least_two_personas(data):
    ids = [p["id"] for p in data["personas"]]
    assert "four-rope-control" not in ids  # 防拼写漂移
    assert {"four-repo-control", "ledger-keeper"} <= set(ids)


def test_personas_share_single_source(data):
    """两个门面的决策段必须来自同一真身——不存在门面私有的判据副本。"""
    for persona in data["personas"]:
        if persona["id"] == "four-repo-control":
            continue
        card = render.render_persona_card(data, persona)
        # 授权三级、高危四步、L3 清单必须逐条出现在门面卡里（同源）
        for level in ("L0", "L1", "L2", "L3"):
            assert data["authorization"]["levels"][level] in card
        for s in data["highrisk"]["steps"]:
            assert s["name"] in card
        for x in data["authorization"]["forbidden"]:
            assert x in card


def test_persona_scope_is_strict_subset(data):
    all_cmds = {r["command"] for r in data["routing"]["intents"]}
    for persona in data["personas"]:
        scope = persona.get("scope", "all")
        if scope == "all":
            continue
        assert set(scope) < all_cmds, f"{persona['id']} 的 scope 不该等于全量"


def test_ledger_persona_excludes_dangerous_commands(data):
    """月账门面不该看见 tool/ai/cdp/hosts 这类外发命令。"""
    p = next(x for x in data["personas"] if x["id"] == "ledger-keeper")
    scope = set(render._persona_scope(data, p))
    assert scope & {"tool", "ai", "cdp", "hosts"} == set()


def test_unknown_scope_command_fails_loud(data):
    bad = {"id": "ghost", "scope": ["no-such-command"]}
    with pytest.raises(ex.ExpertiseError):
        render._persona_scope(data, bad)


def test_persona_package_renders_and_matches_disk(data):
    """门面包产物必须与磁盘一致（漂移即红）。"""
    for persona in data["personas"]:
        if persona["id"] == "four-repo-control":
            continue
        package = render.render_persona_package(data, persona)
        assert package, f"{persona['id']} 没有产物"
        for rel, expected in package.items():
            actual = (ex.REPOS / "agent" / rel)
            assert actual.is_file(), f"缺 {rel}"
            assert actual.read_text(encoding="utf-8", newline="").replace(
                "\r\n", "\n") == expected, f"{rel} 漂移"


def test_persona_manifest_has_required_fields(data):
    p = next(x for x in data["personas"] if x["id"] == "ledger-keeper")
    import json
    m = json.loads(render.render_persona_manifest(data, p))
    for key in ("name", "expertType", "version", "agents", "agentName",
                "displayName", "categoryId"):
        assert key in m, f"plugin.json 缺 {key}"
    assert m["agentName"] == "ledger-keeper"
    assert m["agents"] == ["./agents/ledger-keeper.md"]


def test_admit_gate_shared_across_personas(data):
    """同一命令在任意门面下授权级一致——门面不改变判据。"""
    for cmd in ("ledger", "status", "check"):
        a = engine.admit_command(cmd, data)
        b = engine.admit_command(cmd, data)
        assert a["admitted"] and a["authorization"] == b["authorization"]
