"""接线自检：版本边与三态（ok/gap/fail）的最小回归。"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent import wiring


def test_version_edge_detects_drift(tmp_path):
    (tmp_path / "govrule" / "tools" / "gate" / "governance").mkdir(parents=True)
    (tmp_path / "allin-governance").mkdir()
    gen = tmp_path / "govrule" / "tools" / "gate" / "governance" / "GENERATED.json"
    ver = tmp_path / "allin-governance" / "VERSION"
    gen.write_text(json.dumps({"version": "2.5.0"}), encoding="utf-8")
    ver.write_text("2.5.9", encoding="utf-8")
    edge = {"via": "govrule/tools/gate/governance/GENERATED.json",
            "target": "allin-governance/VERSION"}
    ok, detail = wiring._check_version(tmp_path, edge)
    assert ok is False and "2.5.0" in detail and "2.5.9" in detail

    ver.write_text("2.5.0", encoding="utf-8")
    ok, _ = wiring._check_version(tmp_path, edge)
    assert ok is True


def test_gap_is_not_pass_and_not_fail(tmp_path):
    (tmp_path / "govrule").mkdir()
    (tmp_path / "agent").mkdir()
    edge = {"from": "govrule", "target": "agent", "runtime": "github-remote"}
    ok, detail = wiring._check_config(tmp_path, edge)
    assert ok is None and "gap" in detail
