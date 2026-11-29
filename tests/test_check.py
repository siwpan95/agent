"""`agent check` 的解释器解析：**调用**别仓能力，而不是把别仓的包搬进本仓环境。

这条边界踩过：把 govrule 装进 agent 的解释器会让「谁拥有这个能力」变模糊，
一旦两边版本不同，跑出来的判据就没人说得清是哪一版。所以 check 只认两件事：
govrule 自己的 venv、以及它自己的仓根（cwd）。
"""
from __future__ import annotations

import sys

from agent import check


def _venv_python(home):
    if sys.platform == "win32":
        return home / ".venv" / "Scripts" / "python.exe"
    return home / ".venv" / "bin" / "python"


def test_prefers_govrule_own_venv(tmp_path):
    home = tmp_path / "govrule"
    exe = _venv_python(home)
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    assert check._govrule_python(home) == str(exe)


def test_falls_back_to_current_interpreter(tmp_path):
    assert check._govrule_python(tmp_path / "agent") == sys.executable


def test_reports_env_instead_of_passing_when_interpreter_is_broken(tmp_path, monkeypatch):
    """解释器跑不起来 ⇒ exit 2。**不能**退化成「0 个仓未通过」。"""
    (tmp_path / "govrule" / "rules").mkdir(parents=True)
    monkeypatch.setattr(check, "_govrule_python", lambda home: str(tmp_path / "nope" / "python"))
    assert check.run(tmp_path) == 2


def test_json_keeps_interpreter_for_diagnosis(tmp_path, monkeypatch, capsys):
    (tmp_path / "govrule" / "rules").mkdir(parents=True)
    for name in check.MANAGED:                   # 四个仓都在，才谈得上「全部通过」
        (tmp_path / name).mkdir(exist_ok=True)
    monkeypatch.setattr(check, "_govrule_python", lambda home: sys.executable)
    monkeypatch.setattr(check, "_govrule_version", lambda py, home: "govrule 9.9.9")

    class _Done:
        returncode = 0
        stdout = "== x | 1 rule(s) | scanned 3 | blocking 0 | verdict pass | exit 0\n"
        stderr = ""

    # 判据本身不在这里测：只验「用什么解释器、在哪个 cwd 跑」这件事被记下来了。
    monkeypatch.setattr(check.subprocess, "run", lambda *a, **k: _Done())
    assert check.run(tmp_path, as_json=True) == 0
    out = capsys.readouterr().out
    assert '"python"' in out and '"home"' in out
