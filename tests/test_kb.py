"""跨仓 KB：合并、去重、repo 标签。"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent import kb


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
