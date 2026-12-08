"""`agent check` —— 一条命令看四仓是否真的被同一套判据管着。

为什么需要它：`govrule` 是判据的声明式表达，`allin` 的 20 道 Python 门禁是参照实现。
此前 govrule 只在 `agent verify` 里被调一次（只判契约），等于「装了没用」。
本命令把 govrule 变成**每次都能跑的例行判据**：

    agent check            # 四仓逐个跑 govrule，任一 fail 即 exit 1
    agent check --json     # 机读

口径（刻意保守）：
* **只看 verdict，不看 warn**。warn 是存量提示，不是阻断；
* govrule 不可用 ⇒ 如实 `unknown`，exit 2 —— 不假装通过；
* 规则路径取 `<发布区>/govrule/rules`，可用 `GOVRULE_RULES` 覆盖；
* **解释器用 govrule 自己的 venv**（`<发布区>/govrule/.venv`），cwd 固定为 govrule 仓根。
  前者因为「装到别处即错误」（四仓 venv 边界是刻意的，agent 要的是调用而不是搬包）；
  后者因为 `python -m` 会把 cwd 塞进 `sys.path[0]`，从发布区根跑会被同名目录遮蔽
  （govrule 1.31.9 已能从任意 cwd 自愈，这里仍然钉住 cwd：多一道，不靠对方的善意）。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

MANAGED = ("agent", "allin", "allin-governance", "govrule", "allin-PKM")


#: 本仓自身声明的版本（`manifest.yml` 的 `version:`）与打包版本必须硬相等。
#: 2026-12-01 实测撞到：manifest 写 1.0.0、pyproject 写 1.0.2，落差两个版本而无人发现——
#: manifest 是**对外契约**（别人照它判断「我装的是哪个 agent」），它错了比 pyproject 错了更糟。
def _contract_version_problems(home: Path) -> list[str]:
    """本仓契约版本 ↔ 打包版本，逐处比对（缺一处也算问题，不许「缺席即通过」）。"""
    import re

    problems: list[str] = []
    manifest = home / "manifest.yml"
    pyproject = home / "pyproject.toml"

    m_ver = ""
    if manifest.is_file():
        m = re.search(r"(?m)^version:\s*([0-9][\w.+-]*)\s*$",
                      manifest.read_text(encoding="utf-8", errors="replace"))
        m_ver = m.group(1) if m else ""
        if not m_ver:
            problems.append("manifest.yml 里没有 version 字段")
    else:
        problems.append("缺 manifest.yml（契约文件不在 = 无法核对）")

    p_ver = ""
    if pyproject.is_file():
        text = pyproject.read_text(encoding="utf-8", errors="replace")
        m = re.search(r'(?m)^version\s*=\s*"([^"]+)"', text)
        if m:
            p_ver = m.group(1)
        else:
            # dynamic = ["version"] 的仓：版本真身在包内，读 __version__
            for cand in sorted(home.glob("*/_version.py")) + sorted(home.glob("*/__init__.py")):
                m2 = re.search(r'(?m)^__version__\s*=\s*"([^"]+)"',
                               cand.read_text(encoding="utf-8", errors="replace"))
                if m2:
                    p_ver = m2.group(1)
                    break
    if not p_ver:
        problems.append("读不到打包版本（pyproject 既无静态 version，包内也无 __version__）")

    if m_ver and p_ver and m_ver != p_ver:
        problems.append(f"manifest.yml={m_ver} ≠ 打包版本={p_ver}")
    return problems



def _expertise_row(repos: Path) -> dict:
    """决策内核门禁（SPEC-300 P1）：真身 schema + C4 反查 + 两处投影漂移。

    与 govrule 无关、离线可判。裸仓/临时仓没有决策真身时跳过（与 pkm-index
    「无 INDEX 跳过」同口径）——「没有这个子系统」不等于「子系统坏了」。
    """
    exp = repos / "agent" / "expertise.yml"
    if not exp.is_file():
        return {"repo": "agent-expertise", "verdict": "pass", "blocking": 0,
                "detail": "无决策真身（跳过）"}
    try:
        from . import expertise as ex
        from .expertise import render as ex_render
        data = ex.load(exp)
        problems = ex.validate(data)
        skill = repos / "agent" / ex_render.SKILL_REL
        card = repos / "agent" / ex_render.CARD_REL
        if not skill.is_file() or skill.read_text(encoding="utf-8", newline="").replace(
                "\r\n", "\n") != ex_render.render_skill(data):
            problems.append("标准 SKILL.md 投影漂移")
        if card.is_file():
            actual = card.read_text(encoding="utf-8", newline="")
            _seg, expected = ex_render._card_expected(data, actual)
            if actual.replace("\r\n", "\n") != expected:
                problems.append("主卡 EXPERTISE 段投影漂移")
        else:
            problems.append("主卡缺失")
    except Exception as exc:  # noqa: BLE001 - 门禁自身异常即红，不静默跳过
        problems = [f"决策内核门禁异常：{exc}"]
    return {"repo": "agent-expertise", "verdict": "fail" if problems else "pass",
            "blocking": len(problems),
            "detail": "；".join(problems) if problems
                      else "真身 schema + C4 + 双投影一致"}


def _index_fresh_row(repos: Path) -> dict:
    """PKM 生成物新鲜度（P1「只有 --check，没有门禁」的接线 + S2 联邦视图）。

    两类生成物，同一行汇总：
    * 各仓 docs/INDEX.md（带 PKM 生成标记的才查——手写 INDEX 是仓自己的资产）；
    * PKM 的 catalog/federation.md（联邦视图 = f(各仓 pkm.entry.yml)，S2）。
    PKM 不在场时记 fail 并说明——缺席不是通过。
    """
    gen = repos / "allin-PKM" / "scripts" / "gen_index.py"
    fed = repos / "allin-PKM" / "scripts" / "gen_federation.py"
    checked: list[str] = []
    problems: list[str] = []
    for name in MANAGED:
        idx = repos / name / "docs" / "INDEX.md"
        try:
            text = idx.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "generated-by: allin-PKM/scripts/gen_index.py" not in text:
            continue
        if not gen.is_file():
            problems.append(f"{name}: PKM 不在场，无法校验生成物")
            continue
        proc = subprocess.run(
            [sys.executable, str(gen), "--repo", str(repos / name), "--check"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=120,
        )
        checked.append(name)
        if proc.returncode != 0:
            problems.append(f"{name}: 生成物过期（重跑 gen_index --write）")

    # 联邦视图（S2）：catalog/federation.md 必须与各仓 pkm.entry.yml 同步
    fed_out = repos / "allin-PKM" / "catalog" / "federation.md"
    if fed.is_file():
        proc = subprocess.run(
            [sys.executable, str(fed), "--root", str(repos),
             "--out", str(fed_out), "--check"],
            capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=180,
        )
        checked.append("federation")
        if proc.returncode != 0:
            problems.append("allin-PKM: 联邦视图过期（重跑 gen_federation --write）")

    if not checked and not problems:
        return {"repo": "pkm-index", "verdict": "pass", "blocking": 0,
                "detail": "无生成型 INDEX（跳过）"}
    return {
        "repo": "pkm-index",
        "verdict": "fail" if problems else "pass",
        "blocking": len(problems),
        "detail": "；".join(problems) if problems
                  else f"{len(checked)} 项生成物最新（{'/'.join(checked)}）",
    }


def _rules_dir(repos: Path) -> Path:
    env = os.environ.get("GOVRULE_RULES")
    return Path(env) if env else repos / "govrule" / "rules"


def _govrule_home(repos: Path) -> Path:
    """govrule 仓根：`-m govrule` 的 cwd 与 venv 的定位基准。"""
    env = os.environ.get("GOVRULE_ROOT")
    return Path(env) if env else repos / "govrule"


def _govrule_python(home: Path) -> str:
    """govrule 的解释器：优先它自己的 venv，其次当前解释器。

    不往 agent 的环境里装 govrule：四仓的 venv 边界是刻意的（装到别处即错误），
    这里要的是**调用**，不是把别仓的包搬进来。当前解释器只作为兜底，
    它没有 govrule 时下面的 ENV 分支会如实报错，不会假装通过。
    """
    for cand in (home / ".venv" / "Scripts" / "python.exe", home / ".venv" / "bin" / "python"):
        if cand.is_file():
            return str(cand)
    return sys.executable


def _govrule_version(py: str, home: Path) -> str | None:
    try:
        proc = subprocess.run([py, "-m", "govrule", "--version"], cwd=str(home),
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


def run(repos: Path, *, as_json: bool = False) -> int:
    rules = _rules_dir(repos)
    home = _govrule_home(repos)
    py = _govrule_python(home)
    version = _govrule_version(py, home)
    rows: list[dict] = []
    if version is None:
        detail = (f"govrule 不可用：{py} -m govrule 在 {home} 下跑不起来"
                  "（先给 govrule 仓建 venv 并 pip install -e .）")
        if as_json:
            print(json.dumps({"ok": False, "reason": detail}, ensure_ascii=False))
        else:
            print(f"[ENV] {detail}", file=sys.stderr)
        return 2
    if not rules.is_dir():
        detail = f"规则目录不存在：{rules}（用 GOVRULE_RULES 指定）"
        if as_json:
            print(json.dumps({"ok": False, "reason": detail}, ensure_ascii=False))
        else:
            print(f"[ENV] {detail}", file=sys.stderr)
        return 2

    for name in MANAGED:
        root = repos / name
        if not root.is_dir():
            rows.append({"repo": name, "verdict": "missing", "blocking": None})
            continue
        proc = subprocess.run(
            [py, "-m", "govrule", "run", "--rules", str(rules),
             "--root", str(root), "--quiet"],
            cwd=str(home), capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=900,
        )
        tail = [ln for ln in (proc.stdout or "").splitlines() if "|" in ln]
        last = tail[-1] if tail else ""
        blocking = None
        for token in last.split("|"):
            if "blocking" in token:
                try:
                    blocking = int(token.split()[-1])
                except (ValueError, IndexError):
                    pass
        verdict = {0: "pass", 1: "fail"}.get(proc.returncode, "unknown")
        rows.append({"repo": name, "verdict": verdict, "blocking": blocking,
                     "detail": last.strip()})

    # 先查本仓自己的契约版本（与 govrule 无关、离线可判）。
    # 它排在最前：如果「我是哪个版本」都说不清，后面的四仓判定也失去意义。
    contract_problems = _contract_version_problems(repos / "agent")
    rows.append({
        "repo": "agent-contract",
        "verdict": "fail" if contract_problems else "pass",
        "blocking": len(contract_problems),
        "detail": "；".join(contract_problems) if contract_problems
                  else "manifest.yml 版本 = 打包版本",
    })

    # PKM 生成型 INDEX 的新鲜度（P1：复盘 2026-12-06「只有 --check，没有门禁」的接线）。
    rows.append(_index_fresh_row(repos))

    # 决策内核门禁（SPEC-300 P1）：真身 schema + C4 反查 + 两处投影漂移。
    # 与 govrule 无关、离线可判；任一失败即 blocking，fail-loud。
    rows.append(_expertise_row(repos))

    failed = [r for r in rows if r["verdict"] != "pass"]
    if as_json:
        print(json.dumps({"ok": not failed, "govrule": version, "rules": str(rules),
                          "python": py, "home": str(home), "repos": rows},
                         ensure_ascii=False, indent=2))
    else:
        print(f"{version}  规则 {rules}")
        print(f"解释器 {py}（cwd {home}）")
        print(f"{'仓':<18}{'verdict':<10}{'blocking':<10}证据")
        for r in rows:
            seen = '-' if r["blocking"] is None else r["blocking"]
            print(f"{r['repo']:<18}{r['verdict']:<10}{str(seen):<10}"
                  f"{r.get('detail', '')[:60]}")
        if failed:
            print(f"\n{len(failed)} 个仓未通过；先跑 `agent check --json` 看证据行。")
    return 0 if not failed else 1


def main(argv: list[str] | None = None) -> int:
    import argparse

    from .roots import REPOS
    ap = argparse.ArgumentParser(prog="agent check", description="四仓例行判据（govrule）")
    ap.add_argument("--repos", default=str(REPOS))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    return run(Path(args.repos), as_json=args.json)
