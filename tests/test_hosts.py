"""`agent hosts` 的锁测：URL → 宿主、pushurl 列表、祖先关系。

为什么值得钉：这三个函数决定「仓到底推去哪」。`git remote -v` 只显示 fetch/push 行，
但**没有 pushurl 时 push 走 url**——判错的代价是「以为在同步 GitHub，其实只推了 gitee」。
"""
from __future__ import annotations

import subprocess
from pathlib import Path

from agent.hosts import host_of, push_urls, relation


def test_host_of_handles_both_url_forms():
    assert host_of("https://gitee.com/siwpan/allin.git") == "gitee.com"
    assert host_of("git@github.com:siwpan95/allin.git") == "github.com"
    assert host_of("ssh://git@github.com/x/y.git") == "github.com"
    assert host_of("") == ""


def test_push_urls_falls_back_to_url_and_lists_both(tmp_path: Path):
    repo = tmp_path / "r"
    repo.mkdir()
    git = ["git", "-C", str(repo)]
    subprocess.run(git + ["init", "-q"], check=True)

    subprocess.run(git + ["remote", "add", "origin", "https://gitee.com/o/r.git"], check=True)
    assert push_urls(repo) == ["https://gitee.com/o/r.git"]      # 无 pushurl ⇒ 回落 url

    subprocess.run(git + ["remote", "set-url", "--add", "--push", "origin",
                          "https://gitee.com/o/r.git"], check=True)
    subprocess.run(git + ["remote", "set-url", "--add", "--push", "origin",
                          "https://github.com/o/r.git"], check=True)
    assert push_urls(repo) == ["https://gitee.com/o/r.git", "https://github.com/o/r.git"]


def test_relation_reports_unknown_without_remote_sha(tmp_path: Path):
    repo = tmp_path / "r"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    assert relation(repo, "a" * 40, "") == "unknown"
    assert relation(repo, "a" * 40, "a" * 40) == "same"
