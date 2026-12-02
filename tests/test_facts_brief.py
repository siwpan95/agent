"""事实面与 brief 的机读契约（L5，2026-12-01）。

锁三件事，都是「换个人来改就会悄悄坏掉」的那种：

1. **brief 不许有第三方依赖**——`pyproject.toml` 的 `dependencies = []`，而
   `brief` 是入口的一部分。实测过：加一行 `import yaml`，本机（装了 yaml）看不出来，
   新机一进门就 ModuleNotFoundError。所以这条用「本解释器能不能跑」来锁。
2. **facts 读不到要「响」不要「空」**——`(None, 原因)` 而不是 `{}`。
   空的 payload 会让调用方以为「事实就是没有」，这是最坏的一种绿。
3. **C4：活着的子命令都登记了**——只靠 C3（登记的都活着）时，漏登记不让任何检查变红。

前置：allin 仓与本仓同发布区。缺仓时 skip 并写明原因——SKIP ≠ 通过。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from agent.__main__ import subcommands
from agent.capabilities import load, undeclared

ROOT = Path(__file__).resolve().parent.parent
REPOS = ROOT.parent
ALLIN = REPOS / "allin"
FACTS_READ = ALLIN / "tools" / "gate" / "facts_read.py"

needs_allin = pytest.mark.skipif(
    not FACTS_READ.is_file(),
    reason=f"allin 仓不在预期位置（{ALLIN}）：联邦读没有分母，SKIP ≠ 通过",
)


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "agent", *args], cwd=str(ROOT),
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=180)


# ---------------------------------------------------------------- C4（离线可跑）

def test_subcommands_come_from_the_real_parser():
    """反查读的是 parser 本身，不是源码正则——所以新增子命令一定看得见。"""
    names = subcommands()
    assert {"check", "facts", "brief"} <= set(names), names
    assert names == sorted(names), "返回顺序要稳定（给 diff 和人读）"


def test_catalog_declares_every_live_subcommand():
    """C4：漏登记即红。这条是上游纪律的机器形态，别改成 len()>0 之类的弱断言。"""
    missing = undeclared("agent")
    assert missing == [], (
        f"这些子命令活着但没登记进 capabilities.yml：{missing}。"
        "登记漏一条，读目录的人就会以为它不存在。"
    )


def test_undeclared_is_not_vacuous(monkeypatch):
    """反向证明：把登记删掉，C4 必须报出来——否则这条检查只是摆设。"""
    real = load

    def broken() -> dict:
        data = real()
        for g in data["groups"]:
            if g["id"] == "agent":
                g["capabilities"] = [c for c in g["capabilities"]
                                     if c["id"] not in ("facts", "check")]
        return data

    monkeypatch.setattr("agent.capabilities.load", broken)
    assert undeclared("agent") == ["check", "facts"]


# ---------------------------------------------------------------- brief（零依赖）

@needs_allin
def test_brief_runs_without_third_party_deps():
    """brief 只用标准库。CI 的解释器只有 pytest，这条会在 CI 里真咬。

    `--json` 且不给 `--topic`：走最短路径（事实 + 链条 + 契约），不触发 kb 检索。
    """
    proc = _run("brief", "--json")
    assert proc.returncode == 0, f"brief 起不来：{proc.stderr[-600:]}"
    data = json.loads(proc.stdout)
    assert data["schema"] == "agent/brief/v1"
    assert data["contracts"], "四仓契约不该是空的"


@needs_allin
def test_brief_json_has_all_four_sections():
    proc = _run("brief", "--json")
    data = json.loads(proc.stdout)
    assert set(data) == {"schema", "facts", "facts_error", "knowledge", "chain",
                         "contracts", "sections"}
    assert [s["id"] for s in data["sections"]] == ["facts", "knowledge", "chain", "contracts"]
    assert all(s["digest"].startswith("sha256:") for s in data["sections"])
    assert data["knowledge"] is None, "不给 --topic 时知识段必须是 None（而不是空壳）"
    assert "counts" in data["chain"]


# ---------------------------------------------------------------- facts（需 allin）

@needs_allin
def test_facts_payload_shape_is_facts_read_contract():
    """agent 不另加壳：payload 的键就是 facts_read 的键，少一个都是漂移。"""
    from agent import facts
    data, err = facts.payload(REPOS)
    assert data is not None, f"读不到事实：{err}"
    assert set(data) == {"facts_json", "machines", "fact_sources", "bom", "cross_check"}
    assert isinstance(data["cross_check"], list)


@needs_allin
def test_facts_missing_channel_reports_reason_not_empty_dict():
    """通道断了要给原因。给空 dict 等于「事实就是没有」，那是最坏的一种绿。"""
    from agent import facts
    data, err = facts.payload(Path("C:/no-such-repos-root"))
    assert data is None
    assert "facts_read.py" in err, f"原因里要点明找过哪里：{err!r}"


@needs_allin
def test_brief_with_topic_returns_knowledge_pointers():
    proc = _run("brief", "--topic", "门禁三层", "--budget", "200", "--json")
    assert proc.returncode == 0, proc.stderr[-400:]
    kb = json.loads(proc.stdout)["knowledge"]
    assert kb["query"] == "门禁三层"
    assert kb["raw"], "知识段给的是指针文本，不该是空的"
