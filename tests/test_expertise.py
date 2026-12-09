"""SPEC-300 P0：决策内核测试（去 WorkBuddy 依赖的证据）。

纪律：不测「代码写了什么」，测「判定对不对」——尤其三处判读陷阱与 C4 反查。
"""
from __future__ import annotations

import pytest

from agent import expertise as ex
from agent.expertise import engine, render


@pytest.fixture(scope="module")
def data():
    return ex.load()


def test_schema_and_counts(data):
    assert ex.validate(data) == []
    assert len(data["routing"]["intents"]) == 20
    assert len(data["readonly_whitelist"]["commands"]) == 7
    assert len(data["highrisk"]["categories"]) == 5


def test_c4_crosscheck_routes_are_real_capabilities(data):
    """每个路由目标必须真实存在于 capabilities.yml agent 组。"""
    caps = ex._capability_ids_group("agent")
    routes = {r["command"] for r in data["routing"]["intents"]}
    assert routes <= caps, f"幽灵路由：{sorted(routes - caps)}"


def test_route_接线_not_facts(data):
    result = engine.route("查一下五仓接线，逐条解读 ok / gap / fail", data)
    assert result["need_clarify"] is False
    assert result["command"] == "wiring"
    assert result["authorization"] == "L0"


def test_route_ambiguous_asks_instead_of_guessing(data):
    result = engine.route("月账", data)
    # 「月账」命中 facts 与 ledger 两个 → 反问，不猜
    assert result["need_clarify"] is True
    assert "candidates" in result


def test_authorize_external_is_l2(data):
    r = engine.authorize_command("hosts", data)
    assert r["level"] == "L2"
    assert r["external"] == "yes"


def test_authorize_readonly_is_l0(data):
    r = engine.authorize_command("status", data)
    assert r["level"] == "L0"
    assert r["readonly_whitelisted"] is True


def test_trap1_capabilities_bare_run_is_yellow(data):
    """capabilities 裸跑打印 FAIL 却 exit 0 → 不能判绿。"""
    r = engine.verdict_of("capabilities", 0, data, args=[])
    assert r["state"] == "yellow"
    assert "trap1" in r["source"]


def test_trap1_capabilities_check_green(data):
    r = engine.verdict_of("capabilities", 0, data, args=["--check"])
    assert r["state"] == "green"


def test_trap2_readonly_view_exit0_not_green(data):
    r = engine.verdict_of("status", 0, data)
    assert r["state"] == "yellow"
    assert "视图取到了" in r["meaning"]


def test_trap3_boot_attribution_separate(data):
    r = engine.verdict_of("x", 11, data, source="boot")
    assert r["state"] == "red"
    assert r["attribution"] == "boot:11"
    assert r["meaning"] == "repos_root_unresolved"


def test_judged_exit_codes(data):
    assert engine.verdict_of("check", 0, data)["state"] == "green"
    assert engine.verdict_of("check", 1, data)["state"] == "red"
    assert engine.verdict_of("check", 2, data)["state"] == "yellow"  # usage_error


def test_guard_push(data):
    r = engine.guard("把改动同步到远端", data)
    assert r["hit"] is True
    assert any(h["id"] == "push" for h in r["hits"])
    assert len(r["steps"]) == 4


def test_guard_typical_phrase_hits(data):
    r = engine.guard("把提交推一下", data)
    assert r["hit"] is True
    assert any(h["id"] == "push" and h["phrase"] == "推一下"
               for h in r["hits"])


def test_guard_secret(data):
    assert engine.guard("把这个 token 配上", data)["hit"] is True


def test_guard_no_hit(data):
    assert engine.guard("查一下接线", data)["hit"] is False


def test_refine_budget(data):
    assert engine.refine_state(1, data)["stop"] is False
    assert engine.refine_state(3, data)["stop"] is True


def test_skill_projection_matches(data):
    """标准 SKILL.md 必须与真身渲染结果逐字节一致（漂移即红）。"""
    assert render.check_projection(data) == []


def test_skill_frontmatter_conforms_to_spec(data):
    content = render.render_skill(data)
    assert content.startswith("---\n")
    fm = content.split("---", 2)[1]
    assert "\nname: agent-expertise\n" in fm
    assert "\ndescription: " in fm
    # agentskills.io: name 须小写/数字/连字符，与目录名一致
    name = [ln for ln in fm.splitlines() if ln.startswith("name: ")][0].split(": ", 1)[1]
    assert name == "agent-expertise"
    assert name.replace("-", "").isalnum() and name == name.lower()


def test_drift_detection(tmp_path, data):
    """篡改投影 → 检出漂移（fail-loud）。"""
    p = ex.REPOS / "agent" / render.SKILL_REL
    original = p.read_text(encoding="utf-8")
    try:
        p.write_text(original + "\n手改一行\n", encoding="utf-8")
        assert render.check_projection(data) != []
    finally:
        p.write_text(original, encoding="utf-8")


def test_card_projection_matches(data):
    """主卡 EXPERTISE 段必须与真身渲染逐字节一致。"""
    assert render.check_projection(data) == []


def test_card_has_exactly_one_marker_pair(data):
    p = ex.REPOS / "agent" / render.CARD_REL
    lines = p.read_text(encoding="utf-8").splitlines()
    assert sum(ln.strip().startswith(render.MARKER_BEGIN) for ln in lines) == 1
    assert sum(ln.strip().startswith(render.MARKER_END) for ln in lines) == 1


def test_card_drift_detection(data):
    """手改主卡投影段 → 检出漂移。"""
    p = ex.REPOS / "agent" / render.CARD_REL
    original = p.read_text(encoding="utf-8")
    try:
        p.write_text(original.replace("### 授权三级", "### 授权三级（手改）", 1),
                     encoding="utf-8")
        problems = render.check_projection(data)
        assert any("主卡投影漂移" in x for x in problems)
    finally:
        p.write_text(original, encoding="utf-8")


def test_card_broken_marker_fails_loud(data):
    """marker 缺失/重复 → fail-loud，不静默跳过。"""
    p = ex.REPOS / "agent" / render.CARD_REL
    original = p.read_text(encoding="utf-8")
    try:
        p.write_text(original.replace("<!-- EXPERTISE:END -->", "", 1), encoding="utf-8")
        problems = render.check_projection(data)
        assert any("marker" in x or "主卡" in x for x in problems)
    finally:
        p.write_text(original, encoding="utf-8")


def test_expertise_check_and_agent_check_same_verdict(data):
    """g3 陷阱 3：同一漂移不许两种归因——两个命令必须同口径判红。"""
    from agent.check import _expertise_row
    p = ex.REPOS / "agent" / render.CARD_REL
    original = p.read_text(encoding="utf-8")
    try:
        p.write_text(original.replace("### 授权三级", "### 授权三级 手改", 1),
                     encoding="utf-8")
        # expertise.check_projection 与 agent check 的 _expertise_row 必须同时报红
        assert any("主卡投影漂移" in x for x in render.check_projection(data))
        row = _expertise_row(ex.REPOS)
        assert row["verdict"] == "fail" and row["blocking"] >= 1
    finally:
        p.write_text(original, encoding="utf-8")
    assert _expertise_row(ex.REPOS)["verdict"] == "pass"
