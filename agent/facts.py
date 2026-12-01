"""事实面的机读出口：转发 allin 的联邦读，本仓不持有任何事实副本。

## 为什么要有这一层（L5，2026-12-01）

`allin/tools/gate/facts_read.py` 已经把「三处事实源 → 一条命令 + 一个格式」
做完了。但对**消费方**（智能体、脚本、将来的 MCP 出口）还剩三件杂事：
脚本躺在 `allin/tools/gate/` 下、得知道用哪个解释器、退出码 3 是什么意思。
这三件杂事每换一个消费方就要重做一遍，而做错的方式是**静默的**——
找不到就当没有，于是智能体会在「事实为空」的基础上做决定。

`agent facts` 收掉这三件，只留一条命令：

    agent facts            # 人读（用 allin 自己的渲染，本仓不另写一份）
    agent facts --json     # 机读，payload 原样透传
    agent facts --strict   # 交叉校验有分歧即 exit 1

## 边界（与 brief 同一条）

- **不缓存、不搬运**：每次现场调用，agent 仓里不留事实副本（R1 的联邦读纪律：
  逻辑集成而非物理集中）。
- **不另加壳**：`--json` 原样透传 facts_read 的 payload，**不套** `{"schema": ...}`。
  加壳就是给同一批事实再造一份契约，读的人迟早分不清哪份是真的。
- **不改口径**：交叉校验是 facts_read 的判定，这里不做二次裁决——两处裁决必有两套结论。
- **不吞失败**：allin 缺失 / 脚本缺失 / 输出不可解析，一律非 0，并写明找过哪里。

退出码：0 读成功（`--strict` 下无分歧）；1 `--strict` 下有分歧（透传）；
3 环境错误（仓或脚本缺失、调不起子进程）；4 facts_read 的 `--json` 输出不可解析。
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

#: 相对发布区根的脚本位置（写在这里，不在各处再拼一遍路径）
REL = ("allin", "tools", "gate", "facts_read.py")


def script_path(repos_root: Path) -> Path:
    return repos_root.joinpath(*REL)


def run(repos_root: Path, *extra: str) -> subprocess.CompletedProcess:
    """现场调一次 facts_read。

    facts_read 与 machine_index 都只用标准库（这是它们能被任意解释器跑的前提，
    也是这里敢直接用 `sys.executable` 而不猜 allin 的 venv 的原因）。
    """
    script = script_path(repos_root)
    if not script.is_file():
        raise FileNotFoundError(f"找不到联邦读脚本：{script}")
    return subprocess.run([sys.executable, str(script), *extra],
                          cwd=str(script.parents[2]),      # tools/gate/x.py -> 仓根
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=120)


def payload(repos_root: Path) -> tuple[dict | None, str]:
    """给程序用的形态：`(payload, "")` 或 `(None, 失败原因)`。

    返回原因而不是静默 None——`brief` 要把「事实读不到」显示出来，
    否则调用方看到的是「没有事实」，而不是「事实没读到」。
    """
    try:
        p = run(repos_root, "--json")
    except FileNotFoundError as exc:
        return None, str(exc)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"调不起 facts_read：{type(exc).__name__}: {exc}"
    if p.returncode != 0:
        tail = ((p.stdout or "") + (p.stderr or "")).strip().splitlines()
        return None, f"facts_read exit {p.returncode}：{tail[-1][:160] if tail else '（无输出）'}"
    try:
        data = json.loads(p.stdout or "null")
    except ValueError as exc:
        return None, f"facts_read --json 输出不可解析：{exc}"
    if not isinstance(data, dict):
        return None, f"facts_read --json 返回的不是对象：{type(data).__name__}"
    return data, ""


def main(argv: list[str] | None = None) -> int:
    import argparse
    ap = argparse.ArgumentParser(
        prog="facts", description="三处事实源的联邦读（转发 allin，不搬运、不缓存）")
    ap.add_argument("--json", action="store_true", help="机读（payload 原样透传）")
    ap.add_argument("--strict", action="store_true", help="交叉校验有不一致即 exit 1")
    args = ap.parse_args(argv)

    root = Path(__file__).resolve().parent.parent
    repos = root.parent
    extra = (["--json"] if args.json else []) + (["--strict"] if args.strict else [])

    try:
        p = run(repos, *extra)
    except FileNotFoundError as exc:
        print(f"[env] {exc}", file=sys.stderr)
        print(f"[env] 发布区根 = {repos}（agent 与 allin 必须并排）", file=sys.stderr)
        return 3
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[env] 调不起 facts_read：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 3

    out, err = p.stdout or "", p.stderr or ""
    if args.json and p.returncode == 0:
        try:
            json.loads(out)
        except ValueError:
            print("[broken] facts_read --json 输出不可解析，拒绝透传", file=sys.stderr)
            print(out[:400], file=sys.stderr)
            return 4
    sys.stdout.write(out)
    if err:
        sys.stderr.write(err)
    return p.returncode
