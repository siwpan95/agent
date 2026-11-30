"""掌权比例状态机（控制面）：状态、锁、CLI 归本仓，判定委派 govrule。

为什么状态必须住在这里
-----------------------
agent.contract.yml 的 owns 是「需求与装配 / 接线自检 / 交接」，forbids 是
「判据解释 / 机器事实 / 能力实现」；govrule.contract.yml 的 forbids 明确写着
「运行时事实状态」。掌权比例、熔断原因、上次升档时点都是**装配状态**，
不是判据、也不是机器事实——放 govrule 就是越界（实测见过它长出
load_state/save_state/state_lock 一整条状态链）。

因此这里只做三件事：
1. 读写 `state/rollout.yml`（原子写 + 跨进程锁，防丢更新）；
2. 把当前状态与观察信号交给 `govrule rollout-plan` 拿**判定**；
3. 把判定结果落回状态文件，并按退出码回报 CI。

判据语义单点在 govrule：档位序列、sha256 稳定分桶、void 熔断线、反向影子方向
都不在本文件重算。govrule 不可达时不假装通过——直接 exit 2。
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import errno
import json
import os
import subprocess
import sys
import time as _time
from dataclasses import dataclass
from pathlib import Path

import re


# 状态文件是固定两层映射（version + rules.<id>.六个标量），不需要通用 YAML。
# 不引 PyYAML、不复制 govrule 的 445 行 yamlite——那会把判据解析器变成两份实现。
def _unquote(value: str) -> str:
    value = value.strip()
    if value.startswith('"') and value.endswith('"'):
        try:
            return str(json.loads(value))
        except ValueError as exc:
            raise ValueError(f"非法双引号标量：{value}") from exc
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1].replace("''", "'")
    return value


def _parse_state_text(text: str) -> dict:
    """只读本仓写出的形态；任何不认识的键/缩进一律报错，不猜。"""
    version: int | None = None
    rules: dict[str, dict[str, str]] = {}
    current: dict[str, str] | None = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].rstrip() if raw.lstrip().startswith("#") else raw.rstrip()
        if not line.strip():
            continue
        if "\t" in line[:len(line) - len(line.lstrip())]:
            raise ValueError("rollout.yml 不允许 tab 缩进")
        stripped = line.strip()
        indent = len(line) - len(line.lstrip())
        if indent == 0:
            m = re.fullmatch(r"(\w+):\s*(.*)", stripped)
            if not m:
                raise ValueError(f"无法解析顶层行：{stripped!r}")
            key, val = m.group(1), m.group(2).strip()
            if key == "version" and val:
                version = int(val)
            elif key == "rules" and val in ("", "{}"):
                current = None
            else:
                raise ValueError(f"未知的顶层字段：{key!r}")
        elif indent == 2:
            m = re.fullmatch(r"(.+):\s*(.*)", stripped)
            if not m:
                raise ValueError(f"无法解析规则行：{stripped!r}")
            rid = _unquote(m.group(1))
            current = {}
            rules[rid] = current
            if m.group(2).strip():
                raise ValueError(f"规则 {rid!r} 必须是映射，不是标量")
        elif indent == 4:
            m = re.fullmatch(r"(\w+):\s*(.*)", stripped)
            if not m or current is None:
                raise ValueError(f"无法解析字段行：{stripped!r}")
            current[m.group(1)] = _unquote(m.group(2))
        else:
            raise ValueError(f"意外的缩进层级（{indent}）：{stripped!r}")
    return {"version": version, "rules": rules}


def _yaml_str(value: str) -> str:
    """JSON 字符串是 YAML 1.2 的合法双引号标量；压成单行防破坏缩进。"""
    return json.dumps(str(value).replace("\n", " "), ensure_ascii=False)

#: 配置 schema 版本。字段结构变了必须升版本；版本不符报错而不是静默降级
#: （否则「5% 放量」被读成 0%，等于悄悄关掉灰度却无人知晓）。
ROLLOUT_CONFIG_VERSION = 1
DEFAULT_ROLLOUT_CONFIG = "state/rollout.yml"

#: 相等即「未触发」的哨兵；guard 理由来自 govrule，不在本仓拼阈值文案。
EXIT_BLOCKING = 1
EXIT_TOOL_ERROR = 2
EXIT_OK = 0


@dataclass
class RolloutState:
    """单条规则的掌权状态（装配态，不是机器事实）。"""
    rule: str
    percent: int = 0
    direction: str = "forward"
    last_step_at: str = ""
    guard_reason: str = ""
    updated_at: str = ""

    def __post_init__(self) -> None:
        if self.direction not in ("forward", "reverse"):
            raise ValueError(f"direction 必须是 forward/reverse，收到 {self.direction!r}")
        if not 0 <= self.percent <= 100:
            raise ValueError(f"percent 必须在 0..100，收到 {self.percent}")


def _now_iso() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def load_state(path: Path) -> dict[str, RolloutState]:
    """文件不存在 = 全员 0%（最保守，默认影子）。读错就报错，不静默降级。"""
    if not Path(path).exists():
        return {}
    data = _parse_state_text(Path(path).read_text(encoding="utf-8"))
    version = int(data.get("version") or 0)
    if version != ROLLOUT_CONFIG_VERSION:
        raise ValueError(f"rollout 配置版本 {version} 不受支持（当前 {ROLLOUT_CONFIG_VERSION}）")
    raw_rules = data.get("rules") or {}
    out: dict[str, RolloutState] = {}
    for rule, raw in raw_rules.items():
        if not isinstance(raw, dict):
            raise ValueError(f"rollout 配置 {rule!r} 不是映射")
        out[str(rule)] = RolloutState(
            rule=str(rule),
            percent=int(raw.get("percent", 0)),
            direction=str(raw.get("direction") or "forward"),
            last_step_at=str(raw.get("last_step_at") or ""),
            guard_reason=str(raw.get("guard_reason") or ""),
            updated_at=str(raw.get("updated_at") or ""),
        )
    return out


def save_state(path: Path, states: dict[str, RolloutState]) -> None:
    """原子写回（临时文件 + os.replace），按 rule 排序保证 diff 稳定。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"version: {ROLLOUT_CONFIG_VERSION}", "rules:"]
    for rule in sorted(states):
        st = states[rule]
        lines.extend([
            f"  {_yaml_str(rule)}:",
            f"    percent: {st.percent}",
            f"    direction: {_yaml_str(st.direction)}",
            f"    last_step_at: {_yaml_str(st.last_step_at)}",
            f"    guard_reason: {_yaml_str(st.guard_reason)}",
            f"    updated_at: {_yaml_str(st.updated_at)}",
        ])
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp, p)


# --- 并发写锁：读-改-写整段串行化，防两个 advance 互相覆盖 -------------------
STALE_LOCK_SECONDS = 30.0


class LockTimeout(RuntimeError):
    pass


@contextlib.contextmanager
def state_lock(path: Path, timeout: float = 10.0):
    """独占建锁；Windows 上 O_EXCL 撞锁抛 EACCES，与 EEXIST 同等对待。"""
    lock = Path(str(path) + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    deadline = _time.monotonic() + timeout

    def _try_create() -> int | None:
        try:
            return os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except OSError as exc:
            if exc.errno in (errno.EEXIST, errno.EACCES):
                return None
            raise

    fd = None
    while True:
        fd = _try_create()
        if fd is not None:
            break
        try:
            age = _time.time() - lock.stat().st_mtime
        except OSError:
            age = 0.0
        if age > STALE_LOCK_SECONDS:
            try:
                os.unlink(lock)
            except OSError:
                pass
            fd = _try_create()
            if fd is not None:
                break
        if _time.monotonic() >= deadline:
            raise LockTimeout(f"等锁超时：{lock}")
        _time.sleep(0.05)
    try:
        os.write(fd, str(os.getpid()).encode())
        yield
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            lock.unlink()
        except OSError:
            pass


def update_state(path: Path, rule: str, mutate, *, now: str = "") -> RolloutState:
    """锁内完成读-改-写；所有改状态的入口都必须走这里。"""
    with state_lock(path):
        states = load_state(path)
        st = mutate(states)
        states[rule] = st
        save_state(path, states)
        return st


# --- 判定委派：govrule 负责语义，本仓只搬运结果 ------------------------------
def _govrule_python(repos: Path) -> str:
    """优先 govrule 仓内 venv，退回当前解释器。"""
    root = repos / "govrule"
    for rel in ("Scripts/python.exe", "bin/python"):
        cand = root / ".venv" / rel
        if cand.is_file():
            return str(cand)
    return sys.executable


def plan(state: RolloutState, repos: Path, *, new_divergence: bool = False,
         void_rate: float = 0.0, ref_unavailable: bool = False) -> dict:
    """调 govrule 拿纯判定；不可达/输出坏 → 报错，不假装通过。"""
    cmd = [_govrule_python(repos), "-m", "govrule", "rollout-plan",
           "--percent", str(state.percent), "--direction", state.direction,
           "--rule", state.rule,
           "--void-rate", str(void_rate)]
    if new_divergence:
        cmd.append("--new-divergence")
    if ref_unavailable:
        cmd.append("--ref-unavailable")
    proc = subprocess.run(cmd, cwd=str(repos / "govrule"), capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"govrule rollout-plan 失败（exit {proc.returncode}）："
                           f"{(proc.stderr or proc.stdout or '').strip()[:300]}")
    try:
        result = json.loads((proc.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError) as exc:
        raise RuntimeError(f"govrule rollout-plan 输出不可解析：{exc}") from exc
    return result


def advance(path: Path, rule: str, repos: Path, *, now: str = "") -> RolloutState:
    """PROMOTE 后升一档；下一档位由 govrule 给出，不在此重算阶梯。"""
    stamp = now or _now_iso()

    def _mutate(states: dict[str, RolloutState]) -> RolloutState:
        st = states.get(rule, RolloutState(rule=rule))
        verdict = plan(st, repos)
        st.percent = int(verdict["next"])
        st.last_step_at = stamp
        st.updated_at = stamp
        st.guard_reason = ""
        return st

    return update_state(path, rule, _mutate, now=now)


def apply_guard(path: Path, rule: str, repos: Path, *, new_divergence: bool = False,
                void_rate: float = 0.0, ref_unavailable: bool = False,
                now: str = "") -> tuple[RolloutState, bool]:
    """指标守卫：任一触发 → 落盘 0% + 留审计原因（理由串来自 govrule）。"""
    def _mutate(states: dict[str, RolloutState]) -> RolloutState:
        st = states.get(rule, RolloutState(rule=rule))
        verdict = plan(st, repos, new_divergence=new_divergence,
                       void_rate=void_rate, ref_unavailable=ref_unavailable)
        reasons = list(verdict.get("guard") or [])
        if reasons:
            before = st.percent
            st.percent = int(verdict["percent"])   # 判据给的 0
            st.guard_reason = ";".join(reasons)
            st.updated_at = now or _now_iso()
            apply_guard.changed = before != st.percent
        else:
            apply_guard.changed = False
        return st

    st = update_state(path, rule, _mutate, now=now)
    return st, apply_guard.changed


def enable_reverse(path: Path, rule: str, repos: Path, *, now: str = "") -> RolloutState:
    """切换完成进入反向影子：方向语义由 govrule 定义，本仓只记状态。"""
    def _mutate(states: dict[str, RolloutState]) -> RolloutState:
        st = states.get(rule, RolloutState(rule=rule))
        st.direction = "reverse"
        st.updated_at = now or _now_iso()
        return st

    return update_state(path, rule, _mutate, now=now)


def validate(path: Path, repos: Path) -> tuple[bool, list[str]]:
    """机检状态文件：档位/方向合法。档位序列从 govrule 子进程取，不在本仓手抄。"""
    try:
        states = load_state(path)
    except (ValueError, OSError) as exc:
        return False, [f"解析失败：{exc}"]
    py = _govrule_python(repos)
    proc = subprocess.run([py, "-m", "govrule", "rollout-plan", "--emit-steps"],
                          cwd=str(repos / "govrule"), capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        return False, [f"govrule 不可达，无法校验档位（不假装通过）：{(proc.stderr or '').strip()[:200]}"]
    try:
        steps = tuple(int(x) for x in json.loads(proc.stdout.strip().splitlines()[-1])["steps"])
    except (ValueError, KeyError, IndexError) as exc:
        return False, [f"govrule 档位输出不可解析：{exc}"]
    problems: list[str] = []
    for rid, st in states.items():
        if st.percent not in steps and st.percent != 0:
            problems.append(f"{rid}: percent {st.percent} 不在档位序列 {steps}")
        if st.direction not in ("forward", "reverse"):
            problems.append(f"{rid}: direction {st.direction!r} 非法")
    return not problems, problems


# --- CLI ---------------------------------------------------------------------
def main(repos: Path, argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent rollout",
                                 description="掌权比例状态机（状态在本仓，判定委派 govrule）")
    ap.add_argument("--config", type=Path, default=Path(DEFAULT_ROLLOUT_CONFIG))
    ap.add_argument("action", nargs="?",
                    choices=["show", "advance", "guard", "reverse", "validate"],
                    default="validate")
    ap.add_argument("--rule", help="被掌权的 rule_id（validate 不需要）")
    ap.add_argument("--new-divergence", action="store_true")
    ap.add_argument("--void-rate", type=float, default=0.0)
    ap.add_argument("--ref-unavailable", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    cfg = args.config
    if args.action == "validate":
        ok, problems = validate(cfg, repos)
        for q in problems:
            print(f"INVALID {cfg}: {q}", file=sys.stderr)
        if not ok:
            return EXIT_TOOL_ERROR
        print(f"VALID {cfg}: {len(load_state(cfg))} rule(s)，档位与方向合法")
        return EXIT_OK

    if not args.rule:
        print("需要 --rule", file=sys.stderr)
        return EXIT_TOOL_ERROR

    if args.action == "show":
        st = load_state(cfg).get(args.rule, RolloutState(rule=args.rule))
        if args.json:
            print(json.dumps(vars(st), ensure_ascii=False))
        else:
            print(f"{args.rule}: percent={st.percent}% direction={st.direction} "
                  f"last_step_at={st.last_step_at or '-'} updated_at={st.updated_at or '-'}")
            if st.guard_reason:
                print(f"  guard_reason: {st.guard_reason}")
        return EXIT_OK

    try:
        if args.action == "advance":
            st = advance(cfg, args.rule, repos)
            print(f"{args.rule}: {st.percent}% (stepped up, direction={st.direction})")
            return EXIT_OK
        if args.action == "reverse":
            st = enable_reverse(cfg, args.rule, repos)
            verdict = plan(st, repos)
            pair = verdict.get("reverse_pair")
            print(f"{args.rule}: reverse shadow {pair}")
            return EXIT_OK
        st, changed = apply_guard(cfg, args.rule, repos,
                                  new_divergence=args.new_divergence,
                                  void_rate=args.void_rate,
                                  ref_unavailable=args.ref_unavailable)
        if changed:
            print(f"GUARD {args.rule}: drop-to-0%  reason={st.guard_reason} at={st.updated_at}")
            return EXIT_BLOCKING
        print(f"GUARD {args.rule}: 指标正常，保持 {st.percent}%")
        return EXIT_OK
    except (RuntimeError, ValueError) as exc:
        print(f"ROLLOUT FAIL: {exc}", file=sys.stderr)
        return EXIT_TOOL_ERROR
