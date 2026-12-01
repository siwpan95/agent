"""audit 的 CA 复审判据：OVERDUE / DUE / OK / MISSING 四档。"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent import audit as audit_mod
from agent.audit import ca_review
from agent.roots import DATA_ROOT, REPOS


def _repo(tmp_path: Path, entries: list[dict]) -> Path:
    (tmp_path / "trust" / "ca").mkdir(parents=True)
    (tmp_path / "trust" / "ca" / "index.json").write_text(
        json.dumps({"entries": entries}), encoding="utf-8")
    return tmp_path


def test_missing_review_due_fails(tmp_path):
    repo = _repo(tmp_path, [{"file": "a.pem"}])
    res = ca_review(repo, 30)
    assert not res["ok"] and res["missing"][0]["file"] == "a.pem"


def test_overdue_fails(tmp_path):
    repo = _repo(tmp_path, [{"file": "a.pem", "review_due": "2020-01-01"}])
    res = ca_review(repo, 30)
    assert not res["ok"] and res["overdue"][0]["days"] < 0


def test_today_counts_as_due_not_overdue(tmp_path):
    from datetime import date
    repo = _repo(tmp_path, [{"file": "a.pem", "review_due": str(date.today())}])
    res = ca_review(repo, 30)
    assert res["ok"] and res["soon"][0]["days"] == 0


def test_sorted_by_days(tmp_path):
    from datetime import date, timedelta
    d1 = date.today() + timedelta(days=20)
    d2 = date.today() + timedelta(days=5)
    repo = _repo(tmp_path, [
        {"file": "a.pem", "review_due": str(d1)},
        {"file": "b.pem", "review_due": str(d2)},
    ])
    res = ca_review(repo, 30)
    assert [r["days"] for r in res["soon"]] == [5, 20]


def test_main_resolves_root_for_all_entry_flags(monkeypatch, capsys):
    """9c0019f 回归：main() 曾引用未定义的 root，三种入口全崩。

    只测 ca_review() 之类的内部函数拦不住装配层错误，这里打 main()。
    """
    seen = {}

    def fake_ca_review(repo, days):
        seen["ca"] = repo
        return {"ok": True, "reason": "fixture", "overdue": [], "missing": [],
                "soon": [], "fine": []}

    def fake_freshness(repo, days):
        seen["fresh"] = repo
        return True, "fixture"

    def fake_run(govrule_repo, trust_dir, limit):
        seen["govrule"] = govrule_repo
        return {"trust": str(trust_dir), "checked": 0, "failed": [],
                "unsigned": [], "targets": []}

    monkeypatch.setattr(audit_mod, "ca_review", fake_ca_review)
    monkeypatch.setattr(audit_mod, "freshness", fake_freshness)
    monkeypatch.setattr(audit_mod, "run", fake_run)

    rc = audit_mod.main(["--ca-review-days", "30", "--freshness-days", "7", "--json"])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert seen == {"ca": DATA_ROOT, "fresh": DATA_ROOT,
                    "govrule": REPOS / "govrule"}
