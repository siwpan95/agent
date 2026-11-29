"""`agent guide`：新人指南的构建与自检。

测的是**判据**不是文案：
- 版本必须来自各仓真值（读不到要 `unknown`，不许猜）；
- 源里出现未知占位符必须报错（否则产物里会残留 `{{X}}`，读者看到的是模板）；
- 内部链接断了必须报（新人眼里断链 = 文档坏了）；
- `check` 在产物过期时必须判脏（否则“指南已更新”是句空话）。
"""
from __future__ import annotations

import pytest

from agent import guide


def _repos(tmp_path, versions=("1.0.0", "2.5.19", "1.31.11")):
    """造一个只有 pyproject / _version.py / VERSION 的假发布区。"""
    names = ("agent", "allin-governance", "govrule")
    for name, version in zip(names, versions):
        root = tmp_path / name
        root.mkdir(parents=True)
        if name == "govrule":                       # dynamic + _version.py
            (root / "pyproject.toml").write_text(
                '[project]\nname = "govrule"\ndynamic = ["version"]\n', encoding="utf-8")
            pkg = root / "govrule"
            pkg.mkdir()
            (pkg / "_version.py").write_text(f'__version__ = "{version}"\n', encoding="utf-8")
        else:
            (root / "pyproject.toml").write_text(
                f'[project]\nname = "{name}"\nversion = "{version}"\n', encoding="utf-8")
    return tmp_path


def test_versions_reads_three_sources(tmp_path):
    repos = _repos(tmp_path)
    assert guide.versions(repos) == {
        "VERSION_AGENT": "1.0.0",
        "VERSION_GOVERNANCE": "2.5.19",
        "VERSION_GOVRULE": "1.31.11",
    }


def test_version_unknown_when_missing(tmp_path):
    """读不到就 unknown——猜一个版本号会教错人。"""
    (tmp_path / "govrule").mkdir()
    assert guide.versions(tmp_path)["VERSION_GOVRULE"] == "unknown"


def test_unknown_placeholder_is_an_error(tmp_path, monkeypatch):
    src = tmp_path / "x.html.in"
    src.write_text("<p>{{VERSION_NOPE}}</p>", encoding="utf-8")
    with pytest.raises(SystemExit) as ctx:
        guide.render(src, {"VERSION_AGENT": "1"})
    assert "VERSION_NOPE" in str(ctx.value)


def test_check_detects_stale_product(tmp_path, monkeypatch):
    guide_dir = tmp_path / "guide"
    guide_dir.mkdir()
    (guide_dir / "index.html.in").write_text("<p>{{VERSION_AGENT}}</p>", encoding="utf-8")
    (guide_dir / "index.html").write_text("<p>旧内容</p>", encoding="utf-8")
    monkeypatch.setattr(guide, "GUIDE_DIR", guide_dir)
    monkeypatch.setattr(guide, "SOURCES", ("index.html.in",))
    repos = _repos(tmp_path / "repos")
    assert guide.build(repos, check=True) == 1      # 过期 ⇒ 判脏
    assert guide.build(repos) == 0                  # 重建
    assert guide.build(repos, check=True) == 0


def test_check_detects_broken_link(tmp_path, monkeypatch):
    guide_dir = tmp_path / "guide"
    guide_dir.mkdir()
    (guide_dir / "index.html.in").write_text('<a href="nowhere.html">x</a>', encoding="utf-8")
    monkeypatch.setattr(guide, "GUIDE_DIR", guide_dir)
    monkeypatch.setattr(guide, "SOURCES", ("index.html.in",))
    repos = _repos(tmp_path / "repos")
    assert guide.build(repos) == 1

def test_ci_check_uses_published_versions_when_siblings_absent(tmp_path, monkeypatch):
    """CI 只 checkout agent 仓——check 不能因为读不到兄弟仓版本就误报产物过期。

    实测（2026-11-29）：CI 在 dff90f3 上红在「3 个产物过期」，而本地 clean；
    根因是 versions() 读不到同级 govrule/governance，把占位符渲染成 unknown，
    与入库产物里的真版本不同。文档完整性检查不该依赖发版拓扑。
    """
    # 产物里的真版本（与 docs/guide/*.html 实际写法一致）
    source = ("<p>agent {{VERSION_AGENT}}</p>"
              "<p>allin-governance {{VERSION_GOVERNANCE}}</p>"
              "<p>govrule {{VERSION_GOVRULE}}</p>"
              '<a href="style.css">样式</a>')
    monkeypatch.setattr(guide, "GUIDE_DIR", tmp_path)
    (tmp_path / "style.css").write_text("/* fixture */\n", encoding="utf-8")
    for name in guide.SOURCES:
        (tmp_path / name).write_text(source, encoding="utf-8", newline="\n")
    # build 时三仓都在（版本真值）
    real = _repos(tmp_path / "real")
    assert guide.build(real) == 0
    want = (tmp_path / "use.html").read_text(encoding="utf-8")
    assert "2.5.19" in want and "unknown" not in want
    # check 时只有本仓（CI 形态）：从产物反解版本，重算应与产物一致
    empty = tmp_path / "ci"
    empty.mkdir()
    assert guide.versions(empty, from_output=True) == {
        "VERSION_AGENT": "1.0.0",
        "VERSION_GOVERNANCE": "2.5.19",
        "VERSION_GOVRULE": "1.31.11",
    }
    assert guide.build(empty, check=True) == 0
