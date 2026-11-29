"""接线自检：版本边与三态（ok/gap/fail）的最小回归。"""

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent import wiring


def _snapshot_fixture(tmp_path, snap: str, upstream: str, tamper: bool = False):
    gov = tmp_path / "govrule" / "tools" / "gate" / "governance"
    gov.mkdir(parents=True, exist_ok=True)
    (tmp_path / "allin-governance").mkdir(exist_ok=True)
    body = tmp_path / "govrule" / "gates" / "g01.py"
    body.parent.mkdir(parents=True, exist_ok=True)
    body.write_text("print('gate')" + chr(10), encoding="utf-8")
    sha = "sha256:" + hashlib.sha256(body.read_bytes()).hexdigest()
    (gov / "GENERATED.json").write_text(
        json.dumps({"version": snap, "files": {"gates/g01.py": sha}}), encoding="utf-8")
    (tmp_path / "allin-governance" / "VERSION").write_text(upstream, encoding="utf-8")
    if tamper:
        body.write_text("print('edited')" + chr(10), encoding="utf-8")
    return {"via": "govrule/tools/gate/governance/GENERATED.json",
            "target": "allin-governance/VERSION"}


def test_snapshot_integrity_and_skew(tmp_path):
    edge = _snapshot_fixture(tmp_path, "2.5.9", "2.5.9")
    ok, detail = wiring._check_snapshot(tmp_path, edge)
    assert ok is True and "哈希一致" in detail

    # 落后是 gap（发版后的正常状态），不是 fail —— 旧实现在这里假红。
    edge = _snapshot_fixture(tmp_path / "b", "2.5.9", "2.5.10")
    ok, detail = wiring._check_snapshot(tmp_path / "b", edge)
    assert ok is None and "落后" in detail

    # 快照比上游新才是异常。
    edge = _snapshot_fixture(tmp_path / "c", "2.5.10", "2.5.9")
    ok, detail = wiring._check_snapshot(tmp_path / "c", edge)
    assert ok is False and "比上游" in detail

    # 内容被改过 ⇒ 完整性 fail（版本号看不出来这一层）。
    edge = _snapshot_fixture(tmp_path / "d", "2.5.9", "2.5.9", tamper=True)
    ok, detail = wiring._check_snapshot(tmp_path / "d", edge)
    assert ok is False and "清单不符" in detail


def test_gap_is_not_pass_and_not_fail(tmp_path):
    (tmp_path / "govrule").mkdir()
    (tmp_path / "agent").mkdir()
    edge = {"from": "govrule", "target": "agent", "runtime": "github-remote"}
    ok, detail = wiring._check_config(tmp_path, edge)
    assert ok is None and "gap" in detail
