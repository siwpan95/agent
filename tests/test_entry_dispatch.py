"""五仓入口统一收敛（P3）测试。

要证明的三件事：
1. 五仓契约都能读出来，缺失如实报（不跳过、不假装齐备）；
2. entrypoint 分类正确——可转派的给 argv，不可转派的**明说原因**；
3. 转派是透传：退出码原样返回，不解释、不改写。
"""
from __future__ import annotations

import pytest

from agent import entry as E
from agent.roots import REPOS


# ---------- 契约解析 ----------

def test_parse_contract_flat_only():
    text = """# 注释
schema: agent-entry-contract/v1
repo: demo
role: 演示角色
entrypoint: python -m demo --help
nested:
  should: be ignored
"""
    d = E.parse_contract(text)
    assert d["schema"] == "agent-entry-contract/v1"
    assert d["repo"] == "demo"
    assert d["entrypoint"] == "python -m demo --help"
    assert "should" not in d  # 缩进行不进扁平契约


def test_load_contracts_covers_all_managed():
    rows = E.load_contracts(REPOS)
    assert [r["repo"] for r in rows] == list(E.MANAGED)


def test_missing_contract_is_reported(tmp_path):
    rows = E.load_contracts(tmp_path)
    assert all(not r["ok"] for r in rows)
    assert all("缺" in r["reason"] for r in rows)


# ---------- entrypoint 分类 ----------

@pytest.mark.parametrize("ep,kind", [
    ("python -m agent status", "python_module"),
    ("python -m govrule run --rules rules --root .", "python_module"),
    ("python -m allin_governance --help", "python_module"),
    ("npm run check", "npm_run"),
    ('python -c "import json; json.load(open(\'x\'))"', "python_inline"),
    ("repos/agent/docs/guide/index.html", "doc"),
    ("docs/guide.md", "doc"),
    ("", "unknown"),
])
def test_classify_entrypoint(ep, kind):
    assert E.classify_entrypoint(ep)["kind"] == kind


def test_inline_and_doc_are_not_dispatchable():
    for ep in ('python -c "print(1)"', "docs/guide.md", "index.html"):
        cls = E.classify_entrypoint(ep)
        assert cls["kind"] not in E.DISPATCHABLE
        assert cls["reason"]  # 必须给原因，不许静默


# ---------- 矩阵 ----------

def test_matrix_marks_dispatchability():
    rows = {r["repo"]: r for r in E.matrix(REPOS)}
    assert rows["agent"]["dispatchable"] is True
    # govrule 是 python -m，可转派
    assert rows["govrule"]["dispatchable"] is True
    # allin 契约的 entrypoint 是文档路径，不可转派且必须给理由
    assert rows["allin"]["dispatchable"] is False
    assert rows["allin"]["dispatch_reason"]


# ---------- 转派 ----------

def test_dispatch_unknown_repo_is_usage_error():
    assert E.dispatch("no-such-repo", [], REPOS) == 2


def test_dispatch_non_dispatchable_is_precondition_error():
    # allin 的入口是文档，转派必须 exit 3 而不是假装成功
    assert E.dispatch("allin", [], REPOS) == 3


def test_dispatch_dry_run_prints_without_running(capsys):
    rc = E.dispatch("agent", ["--version"], REPOS, dry_run=True)
    out = capsys.readouterr().out
    assert rc == 0
    assert "exec:" in out and "agent" in out


def test_dispatch_passthrough_exit_code():
    """透传：目标仓返回几就返回几（用 agent 自身的 --help 做无害探针）。"""
    rc = E.dispatch("agent", ["--help"], REPOS)
    assert rc == 0
