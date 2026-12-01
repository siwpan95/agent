"""本机月账落账的锁测（2026-11-29）。

三条必须钉住，否则「月账及时落地」会退化成「看起来写了」：

1. **幂等**：同一天跑十次也只落一条（否则定时任务每天把同一段抄一遍）；
2. **只增不改**：追加后原有字节逐字不变（月账是事实源，不是工作稿）；
3. **当天不结**：今天还在写，默认留到明天（`--today` 才强制）。
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import agent.ledger as ledger
from agent.ledger import append_entries, covered_dates, plan, render_day


def _day(date: str, *, sections: int = 3, today_shift: int = 0) -> dict:
    return {
        "date": date,
        "sections": [
            {"title": f"{date} · 第 {i} 件事", "point": f"要点 {i}：" + "细节" * 20,
             "files": [rf"C:\Users\psw\WorkBuddy\2026-11-29-05-38-55\.workbuddy\memory\{date}.md"],
             "late_entry": False, "clock_suspect": False}
            for i in range(1, sections + 1)
        ],
        "commits": ["abcdef0123456789"],
        "repos": ["agent"],
        "late_entries": 0,
        "clock_suspects": 0,
    }


def test_plan_skips_covered_and_today():
    days = [_day("2026-11-01"), _day("2026-11-02"), _day("2026-11-03")]
    todo = plan(days, covered={"2026-11-01"}, today="2026-11-03")
    assert [d["date"] for d in todo] == ["2026-11-02"]


def test_plan_include_today_when_forced():
    days = [_day("2026-11-03")]
    assert plan(days, covered=set(), today="2026-11-03") == []
    assert [d["date"] for d in plan(days, covered=set(), today="2026-11-03",
                                   include_today=True)] == ["2026-11-03"]


def test_render_day_is_short_and_traceable():
    text = render_day(_day("2026-11-03", sections=6), "MACHINE-A", limit=2)
    assert text.startswith("## 2026-11-03 · ")
    assert "（@MACHINE-A）" in text
    # 只展开前 2 条，剩余没被丢掉，而是如实说「另 4 条」
    assert text.count("\n- ") == 3          # 2 条要点 + 1 行「另 N 条」
    assert "另 4 条" in text
    assert "**证据**：" in text
    assert "append-only" in text             # 出处可追


def test_render_day_truncates_long_lines():
    text = render_day(_day("2026-11-03", sections=1), "M", limit=1)
    for line in text.splitlines():
        assert len(line) <= 130, line


def test_append_is_idempotent_and_prefix_untouched(tmp_path: Path):
    ledger = tmp_path / "2026-11.md"
    ledger.write_text("# 旧月账\n\n## 2026-11-01 · 手工条目\n\n原文不可改。\n",
                      encoding="utf-8")
    before = ledger.read_text(encoding="utf-8")

    blocks = [render_day(_day("2026-11-02"), "M"), render_day(_day("2026-11-03"), "M")]
    assert append_entries(ledger, "M", "2026-11", blocks) == 2
    assert append_entries(ledger, "M", "2026-11", blocks) == 0   # 第二次一条不写

    after = ledger.read_text(encoding="utf-8")
    assert after.startswith(before.rstrip("\n"))                  # 只增不改
    assert covered_dates(ledger) == {"2026-11-01", "2026-11-02", "2026-11-03"}
    assert after.count("## 2026-11-02") == 1                      # 没有重复条目


def test_append_creates_header_only_for_new_file(tmp_path: Path):
    ledger = tmp_path / "2026-11.md"
    append_entries(ledger, "MACHINE-B", "2026-11", [render_day(_day("2026-11-05"), "MACHINE-B")])
    text = ledger.read_text(encoding="utf-8")
    assert text.startswith("# MACHINE-B 月账 · 2026-11")
    assert "不跨机合并" in text
    assert covered_dates(ledger) == {"2026-11-05"}


def test_append_follows_existing_line_endings(tmp_path: Path):
    """Windows 上原文件常是 CRLF；混写会让整份文件出现两种行尾。"""
    ledger = tmp_path / "2026-11.md"
    ledger.write_bytes("# 旧\r\n\r\n## 2026-11-01 · 手工\r\n\r\n原文。\r\n".encode("utf-8"))
    append_entries(ledger, "M", "2026-11", [render_day(_day("2026-11-02"), "M")])
    data = ledger.read_bytes()
    assert data.count(b"\r\n") == data.count(b"\n")   # 没有裸 LF


def test_automation_prompt_is_self_contained(tmp_path: Path):
    """换台机只看这张卡就能装 —— 命令、路径、约束、验收都得在里面。"""
    from agent.ledger import automation_prompt

    prompt = automation_prompt(tmp_path, "MACHINE-C", "python.exe")
    for token in ("ledger tick --commit", "ledger status", "ledger push",
                  "每周一", "非周一不推送", "只增不改", "MACHINE-C"):
        assert token in prompt


def test_bare_section_ref_is_normalized():
    """会话记忆里的裸 `§N` 经截断会丢来源，落账后触发 allin 的 D14 判红。

    渲染层一律改写成「第 N 节」——不猜它指哪份文件，只去掉歧义。
    """
    from agent.ledger import _one_line

    assert _one_line("先按 §8.9 拉取远端") == "先按 第 8.9 节 拉取远端"
    assert "第 8.9 节" in _one_line("工作区规范.md §8.9 拉取远端 3 提交"[:50] + " " + "细节" * 60, 40)
    assert "§" not in _one_line("见 §3.5 与 §12 两处" * 30, 60)


def test_commit_survives_non_utf8_hook_output(tmp_path: Path, monkeypatch):
    """pre-commit 的 PowerShell 步骤会吐 GBK；解码失败不能把提交结果吞掉。

    本机实测 0xb2 让 text=True 的读取线程抛 UnicodeDecodeError，
    于是「账写了、提交没做」，自动化每天留一堆脏工作区。
    """
    import subprocess
    from agent.ledger import _commit

    def fake_run(cmd, **kw):
        assert kw.get("errors") == "replace", "subprocess 必须容错解码 hook 输出"
        return subprocess.CompletedProcess(cmd, 0, stdout=b"ok", stderr=b"\xb2 bad")

    monkeypatch.setattr(subprocess, "run", fake_run)
    repos = tmp_path
    ledger = repos / "allin" / "docs" / "事实源" / "机器" / "M" / "月账" / "2026-11.md"
    assert _commit(repos, [ledger], 1, "M") == "已本地提交（未推送）"


def test_prev_month_and_tick_months():
    """月末盲区回归：默认 tick 必须带上上一月，否则每月最后一天永远漏结。

    实测背景（2026-11-30 → 12-01）：11-30 在当月 tick 里是「今天」不结，
    到 12-01 的本月 tick 又不在扫描范围——两头都不管，账就静默地悬着。
    """
    from agent.ledger import prev_month, tick_months

    assert prev_month("2026-12") == "2026-11"
    assert prev_month("2026-01") == "2025-12"      # 跨年归位
    assert tick_months("2026-12", targeted=False) == ["2026-11", "2026-12"]
    # 显式 --month / --ledger 是定向操作，不扩散到上一月
    assert tick_months("2026-12", targeted=True) == ["2026-12"]


def test_flow_reports_env_error_when_script_missing(tmp_path: Path):
    from agent.flow import run

    assert run(tmp_path) == 2


def _fake_git(monkeypatch, *, changed_files: str,
              counts: dict[str, str] | None = None) -> list[tuple[str, ...]]:
    """给 weekly_push 一个可判的 git 世界；不碰真远端。"""
    calls: list[tuple[str, ...]] = []
    pushed = False

    def fake(repo: Path, *args: str):
        nonlocal pushed
        calls.append(args)

        def cp(stdout: str = "") -> subprocess.CompletedProcess:
            return subprocess.CompletedProcess(["git", *args], 0, stdout, "")

        if args[:3] == ("rev-parse", "--abbrev-ref", "HEAD"):
            return cp("master\n")
        if args[0] == "push":
            pushed = True
            return cp("")
        if args[0] in ("status", "fetch"):
            return cp("")
        if args[:3] == ("rev-list", "--left-right", "--count"):
            if pushed:
                return cp("0 0\n")
            return cp((counts or {}).get(args[3], "0 0\n"))
        if args[0] == "log":
            return cp("deadbeefcafe1234567890abcdef1234567890ab\n")
        if args[0] == "diff-tree":
            return cp(changed_files)
        raise AssertionError(f"意外的 git 调用：{args}")

    monkeypatch.setattr(ledger, "_git", fake)
    return calls


def test_weekly_push_blocks_non_ledger_commit(tmp_path: Path, monkeypatch, capsys):
    """自动推送只准送月账；混进 README 就停下，别替人把 WIP 推上线。"""
    (tmp_path / "allin" / ".git").mkdir(parents=True)
    counts = {"HEAD...origin/master": "1 0\n", "HEAD...github/master": "1 0\n"}
    calls = _fake_git(monkeypatch, changed_files="README.md\n", counts=counts)

    assert ledger.weekly_push(tmp_path, require_monday=False) == 1
    out = capsys.readouterr().out
    assert "[BLOCK]" in out and "README.md" in out
    assert not any(c[0] == "push" for c in calls)


def test_weekly_push_pushes_ledger_commits_to_both_remotes(
        tmp_path: Path, monkeypatch, capsys):
    """周一路径：纯月账提交双端推送，且推后核验三端无差异。"""
    (tmp_path / "allin" / ".git").mkdir(parents=True)
    counts = {"HEAD...origin/master": "2 0\n", "HEAD...github/master": "2 0\n"}
    calls = _fake_git(
        monkeypatch,
        changed_files="docs/事实源/机器/M/月账/2026-11.md\n",
        counts=counts,
    )

    assert ledger.weekly_push(tmp_path, require_monday=False) == 0
    out = capsys.readouterr().out
    assert "[OK]" in out and "deadbeef" in out
    assert [c for c in calls if c[0] == "push"] == [
        ("push", "origin", "master"), ("push", "github", "master")]


def test_install_card_prompt_uses_agent_python(tmp_path: Path, monkeypatch, capsys):
    """安装卡里的 `-m agent` 必须走 agent 解释器，不能抄公共核的 venv。

    实测背景（2026-11-29）：远端 fix 把 _python() 塞进 prompt，
    结果 allin 的 venv（有 allin_governance、没 agent）被拿去跑 `-m agent`，
    当场 `No module named agent`。两个解释器必须分工。
    """
    core = tmp_path / "allin" / ".venv" / "Scripts" / "python.exe"
    core.parent.mkdir(parents=True)
    core.write_bytes(b"")
    monkeypatch.delenv("ALLIN_PYTHON", raising=False)
    monkeypatch.setattr(ledger.sys, "executable", "AGENT_PY")

    args = SimpleNamespace(host="M", json=True)
    ledger.install_automation(tmp_path, args)

    card = json.loads(capsys.readouterr().out)
    prompt = card["automation"]["prompt"]
    assert "AGENT_PY -m agent ledger tick --commit" in prompt
    assert "AGENT_PY -m agent ledger push" in prompt
    assert str(core) not in prompt

def test_python_prefers_allin_venv(tmp_path: Path, monkeypatch):
    """解释器要选 allin 仓的 venv：agent 自己没装 allin-governance。

    实测背景（2026-11-29）：本机 `ledger tick` 报 `No module named allin_governance`，
    而 SIWPAN 正常——差异只在解释器，不在逻辑。用 `sys.executable` 就注定「一台能跑、
    一台不能」，与 `agent check` 用 govrule 自己的 venv 是同一条纪律。
    """
    venv = tmp_path / "allin" / ".venv" / "Scripts"
    venv.mkdir(parents=True)
    (venv / "python.exe").write_bytes(b"")
    monkeypatch.delenv("ALLIN_PYTHON", raising=False)
    assert ledger._python(tmp_path).endswith("python.exe")
    assert "allin" in ledger._python(tmp_path)


def test_python_falls_back_and_honours_override(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("ALLIN_PYTHON", raising=False)
    assert ledger._python(tmp_path) == ledger.sys.executable
    monkeypatch.setenv("ALLIN_PYTHON", "/opt/python")
    assert ledger._python(tmp_path) == "/opt/python"
