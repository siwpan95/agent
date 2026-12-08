"""本机月账：把「有会话记忆、但没入账」的日子按日追加进事实源。

为什么需要它
------------
月账做不起来不是能力问题：`allin-governance ledger draft` 早就能扫出 29 天、
250 节、并指出「已入账 7 天 / 未入账 22 天」。缺的是**把落账变成机械动作**——
人不会每天记得跑一条命令。

三条业界做法（照抄，不重造）
--------------------------
* **LOG.md 语法**：`## YYYY-MM-DD · 标题`，正文只放「做了什么 / 证据 / 引用」，
  新条目追加在末尾；条目只增不改，纠错另起一条注明「取代 <日期> 条」。
* **git-standup / DoWhat**：按 author date 切日、按仓分组，只做汇总不做解释。
* **towncrier / changesets 的 CI 口径**：**卡存在性，不卡质量**——
  「这一天有没有一条账」是机器能判的；「写得对不对」留给 review。

纪律
----
* **不跨机**：一台机只写自己那份（铁律 6）。`--host` 可覆盖，但不提供合并。
* **幂等**：按 `## YYYY-MM-DD` 去重；同一天跑十次也只落一条。
* **不覆盖**：只追加，绝不改写既有条目；文件不存在时才建表头。
* **INDEX 同笔登记**：新账本落盘即插一行 FACT + 同步两处份数（D1/D8/D11）——
  不登记的话 pre-commit 必把提交挡下来（2026-12-02 实测）；推送白名单同笔放行 INDEX，
  但「只改 INDEX」仍不推。
* **当天不落**：今天的会话还在写，默认只结昨天及更早（`--today` 可强制）。
* **月末不漏**：默认 tick 同时扫上一月——每月最后一天在当月 tick 里是「今天」不结，
  到次月又不在扫描范围，会永远漏结（2026-11-30 实测漏账，2026-12-01 人工发现）。
  条目仍按日期归属月写入各自的账本文件。
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DATE_HEAD = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})", re.M)
LEDGER_NAME = "月账"
PUSH_REMOTES = ("origin", "github")
PUSH_BRANCH = "master"
#: Gitee 开了「Push 到 GitHub」镜像（2026-12-07 全哥确认）。Gitee 一推成功，镜像常在
#: 本地第二推之前就把 GitHub 的 ref 改到新提交，于是 GitHub 回
#: `remote rejected (is at <new> but expected <old>)`——推送其实已生效。
#: 故判定不能用 push 的退出码，必须回读远端真实 HEAD（2026-12-07 三连推实测）。
MIRROR_RETRIES = 6
MIRROR_INTERVAL = 5.0
#: 自动推送只允许带这些前缀的文件；其它改动宁可卡住，也不顺手替人推上线。
PUSH_ALLOWED_PREFIX = "docs/事实源/机器/"
#: 每月首笔落账要同笔登记 INDEX，否则 D1/D8 把提交挡在 pre-commit。
#: 只在「同笔另有月账文件」时才放行，INDEX 单独一笔仍不推。
INDEX_REL = "docs/INDEX.md"
#: INDEX 事实源登记行（口径与 allin 的 `tools/gate/version_surface.py` 相同）。
FACT_ROW = re.compile(r"^\|\s*FACT-(\d+)\s*\|", re.M)

#: 太泛的节标题：单独当条目标题没有信息量，退回用首个要点。
_GENERIC = {"本轮产出", "校验", "结论", "背景", "目标", "状态", "结果", "计划", "复盘", "小结"}


def host_name() -> str:
    return os.environ.get("ALLIN_MACHINE") or socket.gethostname()


def machine_key(repos: Path, host: str | None = None) -> str:
    """本机在 `事实源/机器/` 下的**目录名**（复用仓库已有大小写）。

    2026-12-09 实测缺陷：`socket.gethostname()` 返回小写 `siwpan`，而仓库目录是
    `SIWPAN`。Windows 文件系统不区分大小写，写入落到同一文件，但**登记的相对路径
    串**是小写 —— 于是 INDEX 里同一个账本被登记成多行（FACT-39 / 51 / 77）。
    这里以仓库现状为准：目录已存在就沿用它的大小写，不存在才用 host 原名。
    """
    h = host or host_name()
    base = repos / "allin" / "docs" / "事实源" / "机器"
    if base.is_dir():
        for p in base.iterdir():
            if p.is_dir() and p.name.lower() == h.lower():
                return p.name
    return h


def month_of(day: _dt.date | None = None) -> str:
    return (day or _dt.date.today()).strftime("%Y-%m")


def prev_month(month: str) -> str:
    """YYYY-MM 的上一个自然月（跨年归位：2026-01 → 2025-12）。"""
    year, mon = int(month[:4]), int(month[5:7])
    if mon == 1:
        year, mon = year - 1, 12
    else:
        mon -= 1
    return f"{year:04d}-{mon:02d}"


def tick_months(month: str, *, targeted: bool) -> list[str]:
    """tick 要扫的月份，条目按日期归属月写入各自账本。

    默认带上上一月：月末最后一天在当月 tick 里是「今天」不结（当天不落纪律），
    到次月又不在扫描范围——两头都不管，就永远漏结。2026-11-30 实测：
    有会话记忆、账上无条目，12-01 的本月 tick 对它视而不见。
    显式 --month / --ledger 是定向操作，不扩散。
    """
    return [month] if targeted else [prev_month(month), month]


def ledger_path(repos: Path, host: str, month: str) -> Path:
    return repos / "allin" / "docs" / "事实源" / "机器" / host / LEDGER_NAME / f"{month}.md"


def covered_dates(path: Path) -> set[str]:
    if not Path(path).is_file():
        return set()
    return set(DATE_HEAD.findall(Path(path).read_text(encoding="utf-8", errors="replace")))


def _short(path: str) -> str:
    return "/".join(Path(path).parts[-4:])


def _clean_title(title: str, date: str) -> str:
    text = re.sub(rf"^{re.escape(date)}\s*[·\-—:：]?\s*", "", str(title or "").strip())
    return text.strip(" ·-—:：") or "工作记录"


def _one_line(text: str, limit: int = 110, tail: str = "…") -> str:
    """压成一行并截断；截断处去掉悬空的连接词与标点，避免「…、」这类断口。

    裸 `§N` 一律改写成「第 N 节」：会话记忆里的 `工作区规范.md §8.9` 经截断后
    会丢掉文件名，落进事实源就成了「指本文件第 8.9 节」的假引用——allin 的
    D14 书写规范判红，账本提交被门禁挡住（本机 2026-11-29 实测）。
    渲染层统一去 §，事实源里只留无歧义的写法。
    """
    flat = " ".join(str(text or "").split())
    flat = re.sub(r"§(\d+(?:\.\d+)*)", r"第 \1 节", flat)
    if len(flat) <= limit:
        return flat
    cut = flat[:limit].rstrip(" 的与和及或、，,；;：:·-—")
    return cut + tail


def render_day(day: dict, host: str, limit: int = 4) -> str:
    """单日条目。格式贴 LOG.md：标题行 + 做了什么 + 证据 + 出处。"""
    date = day["date"]
    # 只保留**有要点**的小节：空要点的小节只剩一个泛标题（实测出现过 `- **任务**`），
    # 落进事实源就是噪音。全空时如实写一行，而不是把日子吞掉。
    sections = [s for s in (day.get("sections") or []) if _one_line(s.get("point", ""))]
    if not sections:
        sections = [{"title": "工作记录", "point": "（当日会话记忆只有标题，无要点）", "files": []}]
    raw_first = _clean_title(sections[0]["title"], date) if sections else "工作记录"
    if len(raw_first) < 4 or raw_first in _GENERIC:
        raw_first = _one_line(sections[0].get("point", ""), 40) if sections else "工作记录"
    lines = [f"## {date} · {_one_line(raw_first, 42)}（@{host}）", "", "**做了什么**："]
    for sec in sections[:limit]:
        full_head = _clean_title(sec["title"], date)
        head = _one_line(full_head, 26)
        point = _one_line(sec.get("point", ""), 96)
        # 与**完整**标题比：截断后的 head 永不等于 first，会导致首条重复成「标题：标题」。
        if head and full_head != raw_first and full_head not in _GENERIC:
            lines.append(f"- **{head}**：{point}" if point else f"- **{head}**")
        else:
            lines.append(f"- {point}" if point else f"- **{head}**")
    extra = len(sections) - limit
    if extra > 0:
        lines.append(f"- 另 {extra} 条未逐条展开（见会话记忆同日小节）")
    lines.append("")

    evidence = []
    files: list[str] = []
    for sec in sections:
        for item in sec.get("files", []):
            if item not in files:
                files.append(item)
    if files:
        evidence.append("会话记忆 " + "、".join(f"`{_short(f)}`" for f in files[:2]))
    commits = day.get("commits") or []
    if commits:
        evidence.append("提交 " + "、".join(f"`{c[:7]}`" for c in commits[:3]))
    if day.get("repos"):
        evidence.append("涉及仓 " + "、".join(day["repos"][:4]))
    if evidence:
        lines += ["**证据**：" + "；".join(evidence), ""]

    marks = []
    if day.get("late_entries"):
        marks.append("补记")
    if day.get("clock_suspects"):
        marks.append("时钟可疑")
    note = "由 `agent ledger tick` 自会话记忆落账（append-only、幂等）"
    if marks:
        note += "；标记：" + "/".join(marks)
    lines.append(f"> {note}；结论以人工复核为准。")
    return "\n".join(lines)


def _header(host: str, month: str) -> str:
    return (
        f"# {host} 月账 · {month}\n\n"
        f"> **本机月度工作记录**（`agent ledger tick` 按日从会话记忆落账）。\n"
        f"> 归属本机事实源、本机自持（铁律 6）；不跨机合并。\n"
        f"> 条目只增不改；纠错另起条目注明「取代 <日期> 条」。\n"
    )


def plan(days: list[dict], covered: set[str], today: str,
         include_today: bool = False) -> list[dict]:
    """挑出「有证据、未入账、且已过当天」的日子。纯函数，便于锁测。"""
    todo = [d for d in days
            if d["date"] not in covered and (include_today or d["date"] < today)]
    return sorted(todo, key=lambda d: d["date"])


def _python(repos: Path) -> str:
    """跑 allin_governance 用哪个解释器：**优先 allin 仓自己的 venv**。

    agent 自己没有装 allin-governance，用 `sys.executable` 时本机会直接
    `No module named allin_governance`（实测：2026-11-29 本机 tick 失败，SIWPAN 上却正常
    ——它那边的解释器恰好装了）。这类「一台机器能跑、另一台不能」的差异，根因永远是
    解释器选择，不是逻辑。与 `agent check` 用 govrule 自己的 venv 是同一条纪律。
    """
    forced = os.environ.get("ALLIN_PYTHON")
    if forced:
        return forced
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python"):
        candidate = repos / "allin" / rel
        if candidate.is_file():
            return str(candidate)
    return sys.executable


def _scan(repos: Path, month: str, host: str, source: Path, ledger: Path) -> dict:
    """调公共核的 ledger draft（机读）——不在 agent 里复制一份扫描逻辑。"""
    with tempfile.TemporaryDirectory(prefix="agent-ledger-") as tmp:
        out = Path(tmp) / f"{month}.md"
        proc = subprocess.run(
            [_python(repos), "-m", "allin_governance", "ledger", "draft",
             "--month", month, "--source", f"{host}={source}",
             "--tz", os.environ.get("ALLIN_TZ", "Asia/Shanghai"),
             "--clock-source", "filesystem mtime",
             "--ledger", str(ledger), "--out", str(out), "--json", "--with-days"],
            capture_output=True, text=True, timeout=300,
        )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "").strip()[:300]
                           or f"ledger draft exit {proc.returncode}")
    return json.loads(proc.stdout)


def status(repos: Path, *, month: str | None = None, host: str | None = None,
           source: Path | None = None, ledger: Path | None = None,
           data: dict | None = None) -> dict:
    month = month or month_of()
    host = machine_key(repos, host)
    source = source or Path(os.environ.get("ALLIN_WORKBUDDY_ROOT", Path.home() / "WorkBuddy"))
    ledger = ledger or ledger_path(repos, host, month)
    data = data or _scan(repos, month, host, source, ledger)
    covered = covered_dates(ledger)
    today = _dt.date.today().isoformat()
    unbooked = plan(data.get("days", []), covered, today)
    pending_today = [d["date"] for d in data.get("days", []) if d["date"] == today
                     and d["date"] not in covered]
    latest = max(covered) if covered else ""
    lag = (_dt.date.fromisoformat(today) - _dt.date.fromisoformat(latest)).days if latest else None
    return {
        "month": month, "host": host, "ledger": str(ledger), "exists": ledger.is_file(),
        "evidence_days": len({d["date"] for d in data.get("days", [])}),
        "covered_days": len(covered),
        "unbooked": [d["date"] for d in unbooked],
        "pending_today": pending_today,
        "latest": latest, "lag_days": lag,
        "ok": not unbooked,
    }


def append_entries(ledger: Path, host: str, month: str, blocks: list[str]) -> int:
    """只追加。返回实际写入条数；已有同日期的条目一律跳过（幂等）。"""
    ledger = Path(ledger)
    ledger.parent.mkdir(parents=True, exist_ok=True)
    covered = covered_dates(ledger)
    fresh = []
    for block in blocks:
        m = DATE_HEAD.search(block)
        if not m or m.group(1) in covered:
            continue
        covered.add(m.group(1))
        fresh.append(block.rstrip())
    if not fresh:
        return 0
    # 行尾跟随既有文件：Windows 上原文件常是 CRLF，混写会让整份文件出现两种行尾
    # （git 会报 "CRLF will be replaced by LF"，逐字节对比时看起来像全文件被改写）。
    raw = ledger.read_bytes() if ledger.is_file() else b""
    crlf = raw.count(b"\r\n")
    nl = "\r\n" if crlf and crlf >= raw.count(b"\n") - crlf else "\n"
    existing = (ledger.read_text(encoding="utf-8", errors="replace")
                if ledger.is_file() else "")
    body = "\n\n".join(b.rstrip() for b in fresh) + "\n"
    if not existing.strip():
        prefix = _header(host, month).rstrip("\n") + "\n\n"
    elif not existing.endswith("\n"):
        prefix = "\n\n"
    else:
        prefix = "\n"
    with ledger.open("a", encoding="utf-8", newline="") as fh:
        fh.write((prefix + body).replace("\n", nl))
    return len(fresh)


def _doc_gates(allin: Path) -> tuple[object, object]:
    """加载 allin 的 INDEX 判据与份数口径——**不复制第二份计数逻辑**。

    2026-12-01 的 `--bump` 根治（`tools/gate/version_surface.py`）已经立下口径：
    `doc_counts()` 直接复用 `docs_index.iter_docs_files()`，与 D8 同源。
    这里照同一条路走，而不是在 agent 里另写一套「数文件」的规则。
    """
    gate = allin / "tools" / "gate"
    if not (gate / "version_surface.py").is_file():
        raise RuntimeError(f"缺 INDEX 登记依赖：{gate / 'version_surface.py'}")
    if str(gate) not in sys.path:
        sys.path.insert(0, str(gate))
    import docs_index  # noqa: E402  （装包/裸 clone 两条回退路由它自己处理）
    import version_surface  # noqa: E402
    return docs_index, version_surface


def register_ledger_in_index(allin: Path, host: str, month: str, day: str) -> list[str]:
    """账本落盘后立刻登记 INDEX.md 并同步两处份数；已登记则原样返回 []。

    实测背景（2026-12-02）：首次落账只写月账文件，pre-commit 的 D1（未登记）+
    D8（自述份数不符）必红，提交被挡；人工补登两次才收口。登记是机械动作，
    不该每月靠人记得做。只增一行 + 改两个数字，既有登记行一字不动。
    """
    docs = allin / "docs"
    index = docs / "INDEX.md"
    rel = f"事实源/机器/{host}/月账/{month}.md"
    if not index.is_file():
        raise RuntimeError("INDEX.md 不存在，无法登记月账")
    raw = index.read_bytes()
    had_bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    if f"]({rel})" in text:                       # 按链接判重，不按 FACT 号（历史有重复号）
        return []
    di, vs = _doc_gates(allin)
    rows = list(FACT_ROW.finditer(text))
    if not rows:
        raise RuntimeError("INDEX.md 里没有 FACT- 登记行，无法插入")
    next_no = max(int(m.group(1)) for m in rows) + 1
    row = (
        f"| FACT-{next_no} | [{host} 月账 · {month}]({rel}) | {day} | "
        f"**本机月度工作记录**（`agent ledger tick` 自会话记忆按日追加，只增不改）："
        f"本机自持、不跨机合并 | `机器/{host}/{host}.md` 月账归属声明 |"
    )
    nl = text.find("\n", rows[-1].end())
    at = len(text) if nl < 0 else nl + 1
    text = text[:at] + row + "\n" + text[at:]
    changes = [f"登记 FACT-{next_no}（{rel}）"]

    actual, total = vs.doc_counts(docs)
    m = di.COUNT_LINE.search("\n".join(text.splitlines()[:20]))
    if not m:
        raise RuntimeError("INDEX.md 头部缺自述份数行，无法同步")
    said = [int(x) for x in m.groups()]
    new = [actual["root"], actual["规范"], actual["事实源"], actual["记录"], total]
    if said != new:
        new_line = "覆盖** 根 %d + 规范 %d + 事实源 %d + 记录 %d = **%d 份**" % tuple(new)
        text = text.replace(m.group(0), new_line, 1)
        changes.append(f"头部自述份数 {said} → {new}")
    sm = vs.SECTION_COUNT.search(text)
    if sm and int(sm.group(2)) != actual["事实源"]:
        text = text[:sm.start(2)] + str(actual["事实源"]) + text[sm.end(2):]
        changes.append(f"事实源段标题 {sm.group(2)} → {actual['事实源']} 份（D11）")

    with index.open("wb") as fh:
        if had_bom:
            fh.write(b"\xef\xbb\xbf")
        fh.write(text.encode("utf-8"))
    return changes


def _commit(repos: Path, ledgers: list[Path], count: int, host: str,
            extra_files: tuple[str, ...] = ()) -> str:
    allin = repos / "allin"
    rels: list[str] = []
    for ledger in ledgers:
        try:
            rels.append(ledger.relative_to(allin).as_posix())
        except ValueError:
            continue
    for extra in extra_files:
        if extra not in rels:
            rels.append(extra)
    if not rels:
        return "跳过提交：月账不在 allin 仓内"
    # pre-commit 的 PowerShell 步骤会吐 GBK 字节（本机实测 0xb2）；text=True 默认
    # 严格 UTF-8 解码会在读取线程里抛 UnicodeDecodeError，把提交结果整个吞掉——
    # 账落了、提交没落，自动化每天留一堆未提交改动。errors="replace" 只影响
    # 我们展示的日志摘要，不影响 git 自身的退出码与提交行为。
    for rel in rels:
        subprocess.run(["git", "-C", str(allin), "add", "--", rel], check=False,
                       capture_output=True, text=True, errors="replace")
    msg = (f"chore(ledger): 本机月账落账 {count} 天（agent ledger tick）\n\n"
           f"自会话记忆按日追加（append-only、幂等）；未改任何既有条目。\n\n"
           f"Machine: {host}\n")
    proc = subprocess.run(["git", "-C", str(allin), "commit", "-m", msg],
                          capture_output=True, text=True, errors="replace")
    if proc.returncode != 0:
        return "提交未完成（钩子或冲突）：" + (proc.stderr or proc.stdout).strip()[:160]
    return "已本地提交（未推送）"


def machines(repos: Path, month: str | None = None) -> list[dict]:
    """只读汇总各机月账的最新条目日期——不读别机内容、不做合并。"""
    month = month or month_of()
    base = repos / "allin" / "docs" / "事实源" / "机器"
    rows = []
    if not base.is_dir():
        return rows
    for machine in sorted(p for p in base.iterdir() if p.is_dir()):
        path = machine / LEDGER_NAME / f"{month}.md"
        dates = covered_dates(path)
        rows.append({"host": machine.name, "exists": path.is_file(),
                     "entries": len(dates), "latest": max(dates) if dates else ""})
    return rows


def _print_status(st: dict, *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(st, ensure_ascii=False, indent=2))
        return
    print(f"月账 {st['month']} · {st['host']}")
    print(f"  有据 {st['evidence_days']} 天 · 已入账 {st['covered_days']} 天 · "
          f"未入账 {len(st['unbooked'])} 天")
    if st["latest"]:
        print(f"  最新入账 {st['latest']}（落后 {st['lag_days']} 天）")
    else:
        print("  尚无入账")
    if st["unbooked"]:
        print("  未入账：" + " ".join(d[5:] for d in st["unbooked"]))
    if st.get("unbooked_prev"):
        print("  上月未入账：" + " ".join(st["unbooked_prev"]))
    if st["pending_today"]:
        print(f"  今天（{st['pending_today'][0]}）待明天结账")
    if not st["exists"]:
        print(f"  账本不存在，tick 时会建表头：{st['ledger']}")
    print("  下一步：agent ledger tick            # 追加落账（只增不改，可 --dry-run）")


def main(repos: Path, args) -> int:
    month = args.month or month_of()
    host = machine_key(repos, args.host)
    source = Path(args.source) if args.source else Path(
        os.environ.get("ALLIN_WORKBUDDY_ROOT", Path.home() / "WorkBuddy"))
    ledger = Path(args.ledger) if args.ledger else ledger_path(repos, host, month)

    if getattr(args, "all", False):
        rows = machines(repos, month)
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        else:
            print(f"各机月账 {month}（只读；不合并）")
            for row in rows:
                tail = row["latest"] or ("账本为空" if row["exists"] else "无账本")
                print(f"  {row['host']:<22}{row['entries']:>3} 条 · {tail}")
        return 0

    if args.action == "push":
        return weekly_push(repos, as_json=args.json)

    if args.action == "install-automation":
        return install_automation(repos, args)

    if args.action == "status":
        try:
            st = status(repos, month=month, host=host, source=source, ledger=ledger)
        except RuntimeError as exc:
            print(f"[ENV] 扫描会话记忆失败：{exc}", file=sys.stderr)
            return 2
        # 月末盲区安全网：上月未结的日子只看本月永远不可见——本月 status 恒显
        # 「未入账 0 天」，漏账就成了静默的（2026-11-30 实测）。上月有漏就并进来。
        try:
            st_prev = status(repos, month=prev_month(month), host=host, source=source)
        except RuntimeError:
            st_prev = None
        st["unbooked_prev"] = sorted(st_prev["unbooked"]) if st_prev else []
        st["ok"] = not st["unbooked"] and not st["unbooked_prev"]
        _print_status(st, as_json=args.json)
        # 落后即 exit 1：给「无人值守的提醒」留一个可判的出口，不靠人记得看。
        return 0 if st["ok"] else 1

    if not (repos / "allin" / "docs" / "事实源" / "机器" / host).is_dir():
        print(f"[ENV] 本机分区不存在：docs/事实源/机器/{host}/（先建分区，工具不代建）",
              file=sys.stderr)
        return 2
    today = _dt.date.today()
    ledgers: dict[str, Path] = {}
    todo_by_month: dict[str, list[dict]] = {}
    for m in tick_months(month, targeted=bool(args.month or args.ledger)):
        led = Path(args.ledger) if args.ledger else ledger_path(repos, host, m)
        ledgers[m] = led
        try:
            data = _scan(repos, m, host, source, led)
        except RuntimeError as exc:
            print(f"[ENV] 扫描会话记忆失败（{m}）：{exc}", file=sys.stderr)
            return 2
        todo = plan(data.get("days", []), covered_dates(led),
                    today.isoformat(), include_today=args.today)[: max(0, args.max)]
        if todo:
            todo_by_month[m] = todo
    if not todo_by_month:
        tally = " · ".join(f"{m} 已入账 {len(covered_dates(led))} 天"
                           for m, led in sorted(ledgers.items()))
        print(f"ledger: 无待落账（{tally}）")
        return 0
    # 陈旧的日子只留存根（1 条 + 证据）：一个月后回看，需要的是一行「那天在做什么」，
    # 不是四条被截断的细节。近 7 天的才展开——那时细节还有用（同 LOG.md 的「短条目」纪律）。
    written_total = 0
    spans: list[str] = []
    commit_ledgers: list[Path] = []
    for m, todo in sorted(todo_by_month.items()):
        blocks = [render_day(day, host,
                             limit=4 if (today - _dt.date.fromisoformat(day["date"])).days <= 7 else 1)
                  for day in todo]
        if args.dry_run:
            print(f"ledger: 将追加 {len(blocks)} 天（{todo[0]['date']} … {todo[-1]['date']}）"
                  f" → {ledgers[m]}\n")
            print("\n\n".join(blocks))
            continue
        written = append_entries(ledgers[m], host, m, blocks)
        written_total += written
        if written:
            spans.append(f"{m}：{todo[0]['date']} … {todo[-1]['date']}")
            commit_ledgers.append(ledgers[m])
    if args.dry_run:
        return 0
    print(f"ledger: 追加 {written_total} 天（{'；'.join(spans) or '-'}）")
    # 新账本落盘后立刻登记 INDEX：漏登则 pre-commit 的 D1/D8 拦下提交（2026-12-02 实测）。
    # 登记与落账同批，不论本次是否 --commit——否则「先 tick 不提交、下次 tick 幂等跳过」
    # 会让新账本永远欠一条 INDEX 登记。
    index_changes: list[str] = []
    if written_total:
        for m, led in sorted(ledgers.items()):
            # 显式 --ledger 是定向操作（常是测试/临时账本），不替它污染正式 INDEX。
            if led != ledger_path(repos, host, m) or not any(
                    p == led for p in commit_ledgers):
                continue
            try:
                index_changes += register_ledger_in_index(
                    repos / "allin", host, m, today.isoformat())
            except RuntimeError as exc:
                print(f"[ENV] INDEX 登记失败（{m}）：{exc}", file=sys.stderr)
                return 2
        if index_changes:
            print("  INDEX: " + "；".join(index_changes))
    if written_total and args.commit:
        extra = (INDEX_REL,) if index_changes else ()
        print("  " + _commit(repos, commit_ledgers, written_total, host, extra_files=extra))
    return 0


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """统一 git 调用：非 UTF-8 的 hook 输出不能把无人值守任务打挂。

    -c core.quotepath=false：git 默认把非 ASCII 路径输出成 `"docs/\\344\\272…"`（字面
    双引号 + 八进制转义）。2026-11-30 实测：push 的纯月账提交检查拿这个转义串去比
    PUSH_ALLOWED_PREFIX，恒不命中 → 真·纯月账提交被 [BLOCK] 误杀（4cd6d17f）。
    关掉 quotePath，路径按原样 UTF-8 出来，前缀判定才成立。
    """
    return subprocess.run(["git", "-C", str(repo), "-c", "core.quotepath=false", *args],
                          capture_output=True, text=True, errors="replace")


def _remote_head(repo: Path, remote: str) -> str:
    """读远端分支的真实 HEAD（不经 remote-tracking ref，免受沙箱吞 refs 影响）。"""
    proc = _git(repo, "ls-remote", remote, f"refs/heads/{PUSH_BRANCH}")
    if proc.returncode != 0:
        return ""
    lines = [line for line in (proc.stdout or "").splitlines() if line.strip()]
    return lines[0].split()[0] if lines else ""


def weekly_push(repos: Path, *, require_monday: bool = True,
                as_json: bool = False) -> int:
    """把 allin 上未推送的月账提交推到双端；前置不满足就 BLOCK，绝不 rebase/强推。

    纪律：只在周一（可关掉供人工排障）、只推 master、只推纯月账提交。
    其它改动一律挡下来——自动推送最怕「顺手把别人的 WIP 送上线」。
    """
    repo = repos / "allin"
    result: dict[str, object] = {
        "date": _dt.date.today().isoformat(), "repo": str(repo),
        "status": "ok", "commits": [], "pushed": [], "mirrored": [],
    }

    def out(msg: str, code: int = 0, status: str = "ok") -> int:
        result["status"] = status
        if as_json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(msg)
        return code

    if require_monday and _dt.date.today().weekday() != 0:
        return out(f"[SKIP] 非周一（{result['date']}）：不推送。", status="skip")
    if not (repo / ".git").exists():
        return out(f"[ENV] allin 仓不存在：{repo}", 2, "env")

    branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if branch.returncode != 0:
        return out(f"[ENV] 读分支失败：{(branch.stderr or branch.stdout).strip()}", 2, "env")
    if branch.stdout.strip() != PUSH_BRANCH:
        return out(f"[BLOCK] 当前分支 {branch.stdout.strip()!r} 不是 {PUSH_BRANCH!r}；不推送。",
                   1, "block")

    dirty = _git(repo, "status", "--porcelain")
    if dirty.returncode != 0:
        return out(f"[ENV] 查工作区失败：{(dirty.stderr or dirty.stdout).strip()}", 2, "env")
    if dirty.stdout.strip():
        return out("[BLOCK] allin 工作区不干净，先人工处理；不自动 add/commit。\n"
                   + dirty.stdout.strip(), 1, "block")

    for remote in PUSH_REMOTES:
        proc = _git(repo, "fetch", remote)
        if proc.returncode != 0:
            return out(f"[ENV] fetch {remote} 失败：{(proc.stderr or proc.stdout).strip()}",
                       2, "env")

    before: dict[str, tuple[int, int]] = {}
    for remote in PUSH_REMOTES:
        proc = _git(repo, "rev-list", "--left-right", "--count",
                    f"HEAD...{remote}/{PUSH_BRANCH}")
        if proc.returncode != 0:
            return out(f"[ENV] 比对 {remote} 失败：{(proc.stderr or proc.stdout).strip()}",
                       2, "env")
        try:
            ahead, behind = (int(x) for x in proc.stdout.split())
        except ValueError:
            return out(f"[ENV] 无法解析 {remote} 计数：{proc.stdout!r}", 2, "env")
        before[remote] = (ahead, behind)
    result["before"] = {r: {"ahead": a, "behind": b} for r, (a, b) in before.items()}
    if any(behind for _, behind in before.values()):
        return out(f"[BLOCK] 本地落后远端：{before}；不 rebase、不强推。", 1, "block")
    if all(ahead == 0 for ahead, _ in before.values()):
        return out("[SKIP] 无待推送提交；三端已一致。", status="skip")

    log = _git(repo, "log", "--format=%H", f"{PUSH_REMOTES[0]}/{PUSH_BRANCH}..HEAD")
    if log.returncode != 0:
        return out(f"[ENV] 列待推送提交失败：{(log.stderr or log.stdout).strip()}", 2, "env")
    commits = [line.strip() for line in log.stdout.splitlines() if line.strip()]
    for sha in commits:
        files = _git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", sha)
        if files.returncode != 0:
            return out(f"[ENV] 查提交文件失败：{(files.stderr or files.stdout).strip()}", 2, "env")
        changed = [f.strip() for f in files.stdout.splitlines() if f.strip()]
        bad = [f for f in changed
               if f != INDEX_REL and not f.startswith(PUSH_ALLOWED_PREFIX)]
        # INDEX 登记是落账的必要同笔改动（否则 D1/D8 拦提交），故随月账放行；
        # 但「只改 INDEX」或「INDEX + 其它改动」仍不推——自动推送只认月账。
        if INDEX_REL in changed and not any(
                f.startswith(PUSH_ALLOWED_PREFIX) for f in changed):
            bad.append(INDEX_REL + "（无月账同笔）")
        if bad:
            return out(f"[BLOCK] {sha[:8]} 含非月账文件：{bad}；不推送。", 1, "block")
    result["commits"] = commits

    head = _git(repo, "rev-parse", "HEAD")
    if head.returncode != 0:
        return out(f"[ENV] 读本地 HEAD 失败：{(head.stderr or head.stdout).strip()}", 2, "env")
    head_sha = head.stdout.strip()

    for remote in PUSH_REMOTES:
        proc = _git(repo, "push", remote, PUSH_BRANCH)
        if proc.returncode == 0:
            result["pushed"].append(remote)
            continue
        # 镜像竞态：Gitee 推成功后镜像常已把 GitHub 的 ref 改到新提交，本地第二推被拒。
        # 以「远端真实 HEAD 是否等于本地 HEAD」判成败，退出码只作线索。
        if _remote_head(repo, remote) == head_sha:
            result["mirrored"].append(remote)
            continue
        return out(f"[ENV] push {remote} 失败：{(proc.stderr or proc.stdout).strip()}",
                   2, "env")

    # 推送后核验：镜像同步有秒级延迟，且 remote-tracking ref 不 fetch 不会更新，
    # 故逐轮 fetch + 比对，最多等 MIRROR_RETRIES × MIRROR_INTERVAL。
    after: dict[str, str] = {}
    for attempt in range(MIRROR_RETRIES):
        for remote in PUSH_REMOTES:
            _git(repo, "fetch", remote)
            proc = _git(repo, "rev-list", "--left-right", "--count",
                        f"HEAD...{remote}/{PUSH_BRANCH}")
            if proc.returncode != 0:
                return out(f"[ENV] 推送后核验失败：{(proc.stderr or proc.stdout).strip()}",
                           2, "env")
            after[remote] = proc.stdout.strip()
        if all(value.split() == ["0", "0"] for value in after.values()):
            break
        if attempt < MIRROR_RETRIES - 1:
            time.sleep(MIRROR_INTERVAL)
    result["after"] = after
    # rev-list --left-right --count 的分隔符是制表符（"0\t0"），不是空格——
    # 2026-11-30 实测：字面比 != "0 0" 会把已对齐误报成 [ENV] 推送后仍未对齐。
    # 按空白切分比较，不依赖分隔符形态。
    if any(value.split() != ["0", "0"] for value in after.values()):
        return out(f"[ENV] 推送后仍未对齐：{after}", 2, "env")
    detail = ""
    if result["mirrored"]:
        detail = f"（{', '.join(str(r) for r in result['mirrored'])} 由 Gitee 镜像先行同步，未重复推）"
    return out(f"[OK] 已推送 {len(commits)} 笔月账提交到 "
               f"{', '.join(PUSH_REMOTES)}{detail}；三端一致于 {commits[-1][:8]}。")


#: 与 2026-11-29 在本机创建的自动化保持一致（2026-11-30 起每周一集中推送）。
#: 改这里就要改那张卡，否则换机装出来的东西不一样。
AUTOMATION_NAME = "本机月账日清（agent ledger tick，T+1）"
AUTOMATION_RRULE = "FREQ=DAILY;BYHOUR=9;BYMINUTE=5"


def automation_prompt(repos: Path, host: str, python: str) -> str:
    ledger = ledger_path(repos, host, month_of())
    return (
        "把本机月账落账（T+1）。在 {agent} 下运行：\n\n"
        "{py} -m agent ledger tick --commit\n\n"
        "它会扫描 {home} 下各会话的 .workbuddy/memory/*.md，把「昨天及更早、有会话记忆、"
        "但还没写进月账」的日子按日追加到 {ledger}，并做一次本地提交（当天不推送）。\n\n"
        "完成后运行 {py} -m agent ledger status，在回复里报告：本月有据 N 天 / 已入账 M 天 / "
        "未入账 K 天。\n\n"
        "推送（仅每周一，按本机日期）：\n"
        "- 非周一：不推送，到此结束。\n"
        "- 周一：无论今天 tick 是否追加条目，都运行 `{py} -m agent ledger push`；"
        "它只推 allin 的纯月账提交到 Gitee + GitHub，并会先检查分支、工作区、远端是否落后、"
        "提交是否只碰月账文件。\n"
        "- 若 push 输出 [BLOCK] / [ENV] 或非 0 退出码，原样转述并停止；"
        "不 rebase、不 force push、不改文件后重试。\n"
        "- 推送成功后，在回复里写明三端一致的 commit hash。\n\n"
        "约束：\n"
        "- 只增不改，不手工编造条目；某天没有会话记忆就不该有账；\n"
        "- 不跨机合并；非周一不推送；周一只走上面的 push 命令；\n"
        "- 若命令输出 [ENV] 开头或非 0 退出码，原样转述错误并停止，不要改用其它方式补写；\n"
        "- 若 K > 0，说明原因（哪几天、为什么），不要重跑超过一次。"
    ).format(agent=repos / "agent", py=python, home=Path.home() / "WorkBuddy", ledger=ledger)


def _prereqs(repos: Path, host: str) -> list[dict]:
    rows = []
    py = _python(repos)
    rows.append({"item": "公共核解释器", "ok": Path(py).is_file(), "detail": py})
    try:
        proc = subprocess.run([py, "-c", "import allin_governance as m;print(m.__version__)"],
                              capture_output=True, text=True, timeout=120)
        ok, detail = proc.returncode == 0, (proc.stdout or proc.stderr).strip()[:80]
    except (OSError, subprocess.SubprocessError) as exc:
        ok, detail = False, f"{type(exc).__name__}: {exc}"
    rows.append({"item": "allin-governance", "ok": ok, "detail": detail})
    rows.append({"item": "allin 仓", "ok": (repos / "allin" / ".git").exists(),
                 "detail": str(repos / "allin")})
    part = repos / "allin" / "docs" / "事实源" / "机器" / host
    rows.append({"item": f"本机分区 {host}", "ok": part.is_dir(), "detail": str(part)})
    ledger = ledger_path(repos, host, month_of())
    rows.append({"item": "本月账本", "ok": True,
                 "detail": ("已存在" if ledger.is_file() else "尚未创建（tick 会建表头）") + f"：{ledger}"})
    return rows


def install_automation(repos: Path, args) -> int:
    """打印安装卡；**不代建**任何系统任务（写调度器属高风险，交给人按卡操作）。"""
    host = machine_key(repos, args.host)
    # 两个解释器别混：prompt 里的 `-m agent` 必须用当前 agent 的解释器；
    # 公共核 allin_governance 才走 _python(repos)（allin 自己的 venv）。
    py = sys.executable
    rows = _prereqs(repos, host)
    prompt = automation_prompt(repos, host, py)
    card = {
        "host": host,
        "prereqs": rows,
        "automation": {"name": AUTOMATION_NAME, "rrule": AUTOMATION_RRULE,
                       "cwd": str(repos / "agent"), "prompt": prompt},
        "fallback": {
            "cmd": (f'@echo off\ncd /d "{repos / "agent"}"\n'
                    f'"{py}" -m agent ledger tick --commit\n'),
            "schtasks": ('schtasks /Create /SC DAILY /ST 09:05 /TN "allin-ledger-tick" '
                         f'/TR "{repos / "agent" / "run-ledger-tick.cmd"}" /F'),
            "push_cmd": (f'@echo off\ncd /d "{repos / "agent"}"\n'
                         f'"{py}" -m agent ledger push\n'),
            "push_schtasks": ('schtasks /Create /SC WEEKLY /D MON /ST 09:20 '
                              '/TN "allin-ledger-push" '
                              f'/TR "{repos / "agent" / "run-ledger-push.cmd"}" /F'),
        },
    }
    bad = [r for r in rows if not r["ok"]]
    if args.json:
        print(json.dumps(card, ensure_ascii=False, indent=2))
        return 1 if bad else 0

    print(f"月账自动化安装卡 · {host}\n")
    for row in rows:
        print(f"  [{'ok' if row['ok'] else '!!'}] {row['item']:<22}{row['detail']}")
    print("\n方式一：WorkBuddy 自动化（推荐）")
    print(f"  名称    {AUTOMATION_NAME}")
    print(f"  频率    每天 09:05（{AUTOMATION_RRULE}）")
    print(f"  工作目录 {repos / 'agent'}")
    print("  提示词  以下整段原样粘贴：")
    print("  " + "-" * 60)
    for line in prompt.splitlines():
        print("  " + line)
    print("  " + "-" * 60)
    print("  建好后跑一次 `agent ledger status`：显示「未入账 0 天」才算装对。")
    print("  注意：CLI 读不到自动化清单，**无法自查是否已存在**；重复创建会在同一天落两次账"
          "（tick 幂等，不会重复写条目，但会多出一次空跑）。")

    print("\n方式二：系统任务计划程序（没有 WorkBuddy 的机器）")
    print(f"  1) 在 {repos / 'agent'} 下新建 run-ledger-tick.cmd：")
    for line in card["fallback"]["cmd"].splitlines():
        print("       " + line)
    print(f"  2) 在 {repos / 'agent'} 下新建 run-ledger-push.cmd（每周一）：")
    for line in card["fallback"]["push_cmd"].splitlines():
        print("       " + line)
    print("  3) 注册（管理员不必需，当前用户即可）：")
    print("       " + card["fallback"]["schtasks"])
    print("       " + card["fallback"]["push_schtasks"])
    print("\n两条路都**不代建**：写系统调度器属高风险，命令给到这里，由你执行。")
    if bad:
        print(f"\n{len(bad)} 项前置不满足，先补齐再装。", file=sys.stderr)
        return 1
    return 0
