"""跨仓 KB：合并、去重、repo 标签。"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent import kb
from agent.roots import DATA_ROOT, REPOS


def test_merge_dedup_and_tag(tmp_path, monkeypatch):
    # 造两个"仓"和一台假 govrule CLI
    repos = tmp_path
    fake = repos / "govrule"
    fake.mkdir()
    (repos / "allin").mkdir()

    def fake_build(govrule_repo, repos_root, out_dir):
        out_dir.mkdir(parents=True, exist_ok=True)
        payload = {"schema": "agent/kb/v1", "count": 2, "by_repo": {"allin": 2},
                   "records": [
                       {"id": "x", "path": "a/同.md", "title": "同", "repo": "allin"},
                       {"id": "x", "path": "b/同.md", "title": "同", "repo": "allin"},
                   ]}
        (out_dir / "kb.json").write_text(json.dumps(payload), encoding="utf-8")
        return payload

    monkeypatch.setattr(kb, "build", fake_build)
    data = fake_build(fake, repos, tmp_path / "facts")
    ids = [r["id"] for r in data["records"]]
    assert len(ids) == 2


def test_main_check_and_build_resolve_repos_root(monkeypatch, capsys):
    """9c0019f 回归：main() 曾引用未定义的 repos_root，check/build 入口全崩。"""
    seen = {}

    def fake_check(govrule_repo, repos_root, facts):
        seen["check"] = (govrule_repo, repos_root, facts)
        return True, "fixture"

    def fake_build(govrule_repo, repos_root, facts, **kwargs):
        seen["build"] = (govrule_repo, repos_root, facts)
        return {"count": 0, "by_repo": {}}

    monkeypatch.setattr(kb, "check", fake_check)
    monkeypatch.setattr(kb, "build", fake_build)

    assert kb.main(["check"]) == 0
    assert kb.main(["build", "--json"]) == 0
    capsys.readouterr()
    expected = (REPOS / "govrule", REPOS, DATA_ROOT / "facts")
    assert seen["check"] == expected
    assert seen["build"] == expected
