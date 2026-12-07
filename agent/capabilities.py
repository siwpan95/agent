"""能力目录：把「四仓有什么」变成可查、可探活的清单。

四个回答：
1. **有哪些** —— 按仓/组列出到子命令一级（`capabilities.yml`，不写在散文里）；
2. **怎么调** —— 每条都是原样 argv，可直接复制执行；
3. **还在不在** —— `--check` 逐条跑 `--help`，退出码非 0 即 FAIL（C3：声明→实物）；
4. **漏没漏** —— `--check` 反查本仓真实子命令，未登记的报出来（C4：实物→声明）。

为什么不是纯文档：内部平台的纪律是「目录必须能被证据反查」——手写 yaml 不算可信，
能跑通才算。这条与 g17（未登记仓）同源：**登记了但跑不通 = 假登记**。

为什么还要 C4：C3 与 C4 是**两种错法**，不是同一件事的强弱版。只有 C3 时，
「新加子命令忘了登记」不会让任何检查变红，目录只是安静地少一条；2026-12-01
实测就撞上了这个形态——`check`（本仓最常跑的命令）从上目录那天起就没登记过。
单向检查永远只能证明它证明的那一半，这与门禁三层防漂移的 C3/C4 是同一个道理。

零依赖：只用标准库 + 子进程。退出码 0 全在 / 1 有缺失或漏登记 / 2 用法错 / 3 目录本身坏。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from .roots import DATA_ROOT, REPOS
CATALOG = DATA_ROOT / "capabilities.yml"     # 数据面：源码锚点，不随 wheel（见 roots.py）
#: 指纹值原地替换用；只认 64 位 hex，避免误伤注释中的示例。
FINGERPRINT_RE = re.compile(r"(fingerprint:\s*)(sha256:[0-9a-f]{64})")


def _python(repo: Path) -> str:
    for rel in ("Scripts/python.exe", "bin/python", "Scripts/python.exe"):
        cand = repo / ".venv" / rel
        if cand.is_file():
            return str(cand)
    return sys.executable


def _module_fingerprint(group: dict) -> str:
    """目标模块哈希：模块源码排序后逐文件计入路径、长度与字节。

    为什么不用 CLI 输出摘要：`--help` 会随运行时/终端宽度变化，跨机不稳；
    目标模块哈希只覆盖源码，稳定、离线、可复核。C3 探活仍负责“能力还活着”，
    fingerprint 负责“声明面背后的实现没被悄悄换掉”。
    """
    import hashlib

    repo = REPOS / group["repo"]
    how = group.get("how") or {}
    files: list[Path] = []
    if "module" in how:
        mod = str(how["module"]).replace(".", "/")
        for rel in (f"src/{mod}", mod):
            base = repo / rel
            if base.is_dir():
                files = sorted(p for p in base.rglob("*.py")
                               if "__pycache__" not in p.parts and ".venv" not in p.parts)
                break
    elif "script" in how:
        script = repo / str(how["script"])
        if script.is_file():
            files = [script]
    if not files:
        raise ValueError(f"group {group['id']} 找不到可哈希的目标模块")
    h = hashlib.sha256()
    for p in files:
        rel = p.relative_to(repo).as_posix()
        # Git 在 Windows 可能 checkout 成 CRLF、CI(Linux) 是 LF；必须归一，
        # 否则同一份源码会在不同平台算出两个 fingerprint（实测 CI 假红）。
        data = p.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(str(len(data)).encode("ascii"))
        h.update(b"\0")
        h.update(data)
    return "sha256:" + h.hexdigest()


def _refresh_fingerprints() -> int:
    """只改 capabilities.yml 中 fingerprint 的值，保留注释、排版与换行符。

    2026-12-07 实测旧实现有两处噪音：① 整行 `"- { ... }"` 重排（逗号后空格形态变了）；
    ② `Path.write_text` 默认换行翻译把 LF 全写成 CRLF。两者叠加 = 106 行文件 106 行全改，
    真变化只有 39 条指纹。现在按值原地替换、按字节写回。
    """
    text = CATALOG.read_bytes().decode("utf-8")
    fps = {g["id"]: _module_fingerprint(g) for g in load()["groups"]}
    out: list[str] = []
    group_id = ""
    in_caps = False
    changed = 0
    for raw in text.splitlines(keepends=True):
        body = raw.rstrip("\r\n")
        ending = raw[len(body):]
        stripped = body.strip()
        if stripped.startswith("- id:"):
            group_id = stripped.split(":", 1)[1].strip()
            in_caps = False
        elif stripped.startswith("capabilities:"):
            in_caps = True
        elif stripped.startswith("- {") and in_caps and group_id:
            body, n = FINGERPRINT_RE.subn(
                lambda m: m.group(1) + fps[group_id], body, count=1)
            changed += n
        out.append(body + ending)
    CATALOG.write_bytes("".join(out).encode("utf-8"))
    print(f"已刷新 {changed} 条 fingerprint")
    return 0


def _parse(text: str) -> dict:
    """极简 YAML 子集解析：只用 `groups:` 下的 `- id/repo/how/capabilities`。

    不引 PyYAML：本仓零依赖是硬约束（换机第一件事是能跑）。
    形态固定、缩进两级，读不懂就报错而不是猜（与 govrule 的 yamlite 同一纪律）。
    """
    groups: list[dict] = []
    cur: dict | None = None
    mode = ""
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip() if raw.lstrip().startswith("#") else raw.rstrip()
        if not line.strip():
            continue
        s = line.strip()
        if s.startswith("- id:"):
            cur = {"id": s.split(":", 1)[1].strip(), "capabilities": [], "how": {}}
            groups.append(cur)
            mode = "group"
        elif s.startswith("repo:") and mode == "group":
            cur["repo"] = s.split(":", 1)[1].strip()
        elif s.startswith("how:") and mode == "group":
            body = s.split(":", 1)[1].strip().strip("{}")
            for part in body.split(","):
                if ":" in part:
                    k, v = part.split(":", 1)
                    cur["how"][k.strip()] = v.strip()
        elif s.startswith("capabilities:") and mode == "group":
            mode = "caps"
        elif s.startswith("- {") and mode == "caps":
            body = s.strip()[3:].rstrip("}")
            item = {}
            # 逗号只在**括号外**才是分隔符：`args: ["a", "b"]` 里的逗号属于列表。
            parts, buf, depth = [], "", 0
            for ch in body:
                if ch == "[":
                    depth += 1
                elif ch == "]":
                    depth -= 1
                if ch == "," and depth == 0:
                    parts.append(buf)
                    buf = ""
                else:
                    buf += ch
            parts.append(buf)
            for part in parts:
                if ":" not in part:
                    continue
                k, v = part.split(":", 1)
                k, v = k.strip(), v.strip()
                if v.startswith("[") and v.endswith("]"):
                    item[k] = [x.strip().strip('"').strip("'") for x in v[1:-1].split(",") if x.strip()]
                else:
                    item[k] = v.strip('"').strip("'")
            cur["capabilities"].append(item)
    if not groups:
        raise ValueError("capabilities.yml 解析不出任何 group（形态变了？）")
    return {"groups": groups}


def load() -> dict:
    return _parse(CATALOG.read_text(encoding="utf-8"))


def _argv(group: dict, cap: dict) -> list[str]:
    repo = REPOS / group["repo"]
    how = group.get("how") or {}
    if "module" in how:
        return [_python(repo), "-m", how["module"], *cap.get("args", [])]
    if "script" in how:
        return [_python(repo), str(repo / how["script"]), *cap.get("args", [])]
    raise ValueError(f"group {group['id']} 没有 how.module / how.script")


def undeclared(only: str | None = None) -> list[str]:
    """C4：真实子命令 → 目录声明（「活着的都登记了吗」）。

    覆盖面是**本仓自己那一组**：只有 `how.module` 指向本包、且 `repo` 就是本仓时，
    才能在同一进程里问 argparse。别的仓要另起进程、还要猜分组，本函数不做——
    **报能报的，不假装全查**（漏报成「已查过且没问题」比不查更坏）。
    """
    from .__main__ import subcommands
    for g in load()["groups"]:
        if only and g["id"] != only:
            continue
        how = g.get("how") or {}
        if how.get("module") != "agent" or g.get("repo") != "agent":
            continue
        declared = {c["id"] for c in g["capabilities"]}
        return [s for s in subcommands() if s not in declared]
    return []


def check(only: str | None = None) -> dict:
    groups = load()["groups"]
    rows = []
    for g in groups:
        if only and g["id"] != only:
            continue
        repo = REPOS / g["repo"]
        present = repo.is_dir()
        try:
            current_fp = _module_fingerprint(g)
        except ValueError as exc:
            current_fp = ""
            rows.append({"group": g["id"], "repo": g["repo"], "id": "(group)",
                         "status": "fail", "detail": f"fingerprint 目标缺失：{exc}",
                         "args": [], "what": "", "fingerprint": ""})
        for cap in g["capabilities"]:
            argv = _argv(g, cap)
            if not present:
                rows.append({**cap, "group": g["id"], "repo": g["repo"],
                             "status": "fail", "detail": f"仓不存在：{repo}"})
                continue
            try:
                p = subprocess.run(argv, cwd=str(repo), capture_output=True, text=True,
                                   encoding="utf-8", errors="replace", timeout=60)
                ok = p.returncode == 0 and not (p.stderr or "").strip().startswith("Traceback")
                tail = ((p.stdout or "") + (p.stderr or "")).strip().splitlines()
                expected = str(cap.get("fingerprint") or "")
                fp_ok = bool(expected) and expected == current_fp
                detail = "exit 0" if ok else (tail[-1][:120] if tail else f"exit {p.returncode}")
                if not fp_ok:
                    detail += f"；fingerprint 不符：expect={expected or '(缺)'} current={current_fp or '(缺)'}"
                rows.append({**cap, "group": g["id"], "repo": g["repo"],
                             "status": "ok" if ok and fp_ok else "fail", "detail": detail})
            except Exception as exc:                    # noqa: BLE001
                rows.append({**cap, "group": g["id"], "repo": g["repo"],
                             "status": "fail", "detail": f"跑不起来：{exc}"})
    miss = undeclared(only)
    return {"rows": rows,
            "ok": all(r["status"] == "ok" for r in rows) and not miss,
            "undeclared": miss}


def render(data: dict, groups: list[dict]) -> str:
    rows = data["rows"]
    by_group: dict[str, list[dict]] = {}
    for r in rows:
        by_group.setdefault(r["group"], []).append(r)
    lines = ["# 四仓能力目录", "",
             "| 组 | 仓 | 条数 | 探活 |", "|---|---|---|---|"]
    for g in groups:
        items = by_group.get(g["id"], [])
        if not items:
            continue
        ok = sum(1 for r in items if r["status"] == "ok")
        probe = "—" if all(r["status"] == "unchecked" for r in items) else f"{ok}/{len(items)}"
        lines.append(f"| {g['id']} | {g['repo']} | {len(items)} | {probe} |")
    total = len(rows)
    ok = sum(1 for r in rows if r["status"] == "ok")
    miss = data.get("undeclared") or []
    tail = "（未探活，加 --check）" if all(r["status"] == "unchecked" for r in rows) else f"，探活通过 **{ok}**"
    if miss:
        tail += f"，**漏登记 {len(miss)}**"
    lines += ["", f"合计 **{total}** 条能力{tail}。", ""]
    bad = [r for r in rows if r["status"] not in ("ok", "unchecked")]
    if bad:
        lines.append("## 探活失败")
        for r in bad:
            lines.append(f"- `{r['group']}/{r['id']}` — {r.get('detail', '')}")
        lines.append("")
    if miss:
        lines.append("## 未登记（C4：活着但没登记）")
        lines.append("登记漏一条，读目录的人就会以为它不存在——新加子命令必须在这里加一行。")
        for m in miss:
            lines.append(f"- `agent {m}`")
        lines.append("")
    lines.append("## 明细")
    for g in groups:
        items = by_group.get(g["id"], [])
        if not items:
            continue
        lines.append(f"### {g['id']}（{g['repo']}）")
        for r in items:
            mark = "ok" if r["status"] == "ok" else "FAIL"
            argv = " ".join(r.get("args", []))
            fp = str(r.get("fingerprint") or "-").replace("sha256:", "")[:12]
            lines.append(f"- [{mark}] **{r['id']}** `{argv}` — {r.get('what','')} "
                         f"(fp `{fp}`)")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="capabilities",
                                 description="四仓能力目录：清单 + 逐条探活")
    ap.add_argument("--check", action="store_true", help="逐条跑 --help，死的报 FAIL")
    ap.add_argument("--refresh-fingerprints", action="store_true",
                    help="重算并写回每条能力的模块哈希（只改 fingerprint 字段）")
    ap.add_argument("--group", help="只查某一组（governance/govrule/agent/allin）")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if args.refresh_fingerprints:
        try:
            return _refresh_fingerprints()
        except (OSError, ValueError) as exc:
            print(f"刷新 fingerprint 失败：{exc}", file=sys.stderr)
            return 3
    try:
        groups = load()["groups"]
    except Exception as exc:                            # noqa: BLE001
        print(f"目录不可读：{exc}", file=sys.stderr)
        return 3
    if not args.check:
        rows = [{"group": g["id"], "repo": g["repo"], "id": c["id"],
                 "args": c.get("args", []), "what": c.get("what", ""),
                 "fingerprint": c.get("fingerprint", ""), "status": "unchecked"}
                for g in groups if not args.group or g["id"] == args.group
                for c in g["capabilities"]]
        data = {"rows": rows, "ok": True, "undeclared": undeclared(args.group)}
    else:
        data = check(args.group)
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(render(data, [g for g in groups if not args.group or g["id"] == args.group]))
    if args.check and not data["ok"]:
        return 1
    return 0
