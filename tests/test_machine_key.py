"""月账机器目录大小写回归（2026-12-09 实测缺陷）。

`socket.gethostname()` 返回小写 siwpan，仓库目录是 SIWPAN；
直接用小写登记会让同一个账本在 INDEX 里出现多行（FACT-39/51/77）。
"""
from pathlib import Path

from agent.ledger import machine_key
from agent.roots import REPOS


def test_machine_key_reuses_repo_casing():
    key = machine_key(REPOS)
    base = REPOS / "allin" / "docs" / "事实源" / "机器"
    if not base.is_dir():
        return
    names = {p.name for p in base.iterdir() if p.is_dir()}
    assert key in names, f"machine_key={key!r} 不在实际目录名集合里：{sorted(names)}"


def test_machine_key_unknown_host_falls_back():
    assert machine_key(REPOS, "no-such-host-xyz") == "no-such-host-xyz"


def test_machine_key_is_case_insensitive_match():
    assert machine_key(REPOS, "siwpan") == machine_key(REPOS, "SIWPAN")
