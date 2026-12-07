"""能力目录与接线方向的锁测（2026-11-29）。

两件事必须钉住：
1. **目录是可解析的、不空的**——`capabilities.yml` 形态一变，`agent capabilities`
   就会静默少列能力（比报错更糟）。
2. **方向判据真的会咬**——反向驱动边必须被判违规，否则「推进方向」只是文档。
"""
from __future__ import annotations

from pathlib import Path

import pytest

from agent.capabilities import load
from agent.wiring import ALLOWED_FLOW, DRIVING, EDGES, direction_violations


def test_catalog_parses_and_covers_four_repos():
    groups = load()["groups"]
    repos = {g["repo"] for g in groups}
    assert repos == {"agent", "allin", "allin-governance", "govrule"}
    total = sum(len(g["capabilities"]) for g in groups)
    assert total >= 40, f"能力条数异常偏少：{total}"


def test_every_capability_has_target_module_fingerprint():
    from agent.capabilities import REPOS, _module_fingerprint

    for g in load()["groups"]:
        # 单仓 CI 只 checkout agent：兄弟仓缺席时跳过指纹计算，
        # 但 capabilities --check 仍会把缺仓判 FAIL，不会把缺席伪装成通过。
        if not (REPOS / g["repo"]).is_dir():
            continue
        expected = _module_fingerprint(g)
        assert expected.startswith("sha256:")
        for c in g["capabilities"]:
            assert c.get("fingerprint") == expected, (g["id"], c["id"])


def test_module_fingerprint_is_line_ending_agnostic(tmp_path, monkeypatch):
    from agent import capabilities

    monkeypatch.setattr(capabilities, "REPOS", tmp_path)
    pkg = tmp_path / "r" / "pkg"
    pkg.mkdir(parents=True)
    target = pkg / "__init__.py"
    group = {"id": "g", "repo": "r", "how": {"module": "pkg"}}

    target.write_bytes(b"a = 1\r\nb = 2\r\n")
    crlf = capabilities._module_fingerprint(group)
    target.write_bytes(b"a = 1\nb = 2\n")
    lf = capabilities._module_fingerprint(group)
    assert crlf == lf


def test_every_capability_has_argv_and_what():
    for g in load()["groups"]:
        for c in g["capabilities"]:
            assert c.get("args"), (g["id"], c)
            assert c.get("what"), (g["id"], c)


def test_real_edges_follow_allowed_direction():
    assert direction_violations(EDGES) == []


def test_reverse_drive_is_rejected():
    bad = EDGES + [{"id": "x", "layer": "需求", "flow": "govrule→allin"}]
    assert any("x" in v for v in direction_violations(bad))


def test_every_driving_edge_declares_flow():
    for e in EDGES:
        if e.get("layer") in DRIVING:
            assert "→" in e.get("flow", ""), e["id"]
            assert tuple(e["flow"].split("→")) in ALLOWED_FLOW, e["id"]


def test_reading_edges_are_exempt():
    assert direction_violations([{"id": "r", "layer": "读取", "flow": "govrule→agent"}]) == []


def test_check_forwards_group(monkeypatch):
    """`--check` 与 `--group` 必须同时到达 capabilities。

    2026-11-29 实测的运算符优先级坑：`A if c else [] + B` 的 `+` 只粘在 `[]` 上，
    于是带上 `--check` 时 `--group` 被丢弃 —— 分组探活实际跑了全部 59 条。
    """
    import agent.__main__ as entry

    seen: dict = {}

    def fake_main(argv):
        seen["argv"] = argv
        return 0

    monkeypatch.setattr("agent.capabilities.main", fake_main)
    assert entry.main(["capabilities", "--check", "--group", "agent"]) == 0
    assert "--check" in seen["argv"]
    assert seen["argv"][seen["argv"].index("--group") + 1] == "agent"


def test_refresh_fingerprints_only_rewrites_values(tmp_path, monkeypatch):
    """刷新指纹只准替换值：注释、排版、CRLF 换行都要原样留住。

    2026-12-07 实测旧实现整行重排 + write_text 换行翻译，106 行文件 106 行全改，
    真变化只有 39 条指纹——这种 diff 噪声会淹掉 review。
    """
    from agent import capabilities

    old = "sha256:" + "0" * 64
    catalog = tmp_path / "capabilities.yml"
    catalog.write_bytes((
        "# 注释必须留\r\n"
        "version: 1\r\n"
        "groups:\r\n"
        "  - id: demo\r\n"
        "    repo: demo\r\n"
        "    how: { module: demo }\r\n"
        "    capabilities:\r\n"
        f'      - {{ id: a,args: ["a","--help"],what: "说明",fingerprint: {old} }}\r\n'
    ).encode("utf-8"))
    monkeypatch.setattr(capabilities, "CATALOG", catalog)
    monkeypatch.setattr(capabilities, "_module_fingerprint",
                        lambda g: "sha256:" + "f" * 64)

    assert capabilities._refresh_fingerprints() == 0
    got = catalog.read_bytes().decode("utf-8")
    assert "fingerprint: sha256:" + "f" * 64 in got
    assert "# 注释必须留\r\n" in got
    assert '      - { id: a,args: ["a","--help"],what: "说明",' in got
    assert got.count("\n") == got.count("\r\n"), "不许混进裸 LF"
