"""掌权比例状态机（控制面）：判定、状态、锁、CLI 全部内嵌在本仓。

为什么不依赖 govrule
---------------------
曾经的版本让本仓每次 advance/guard 都 subprocess 调 `govrule rollout-plan`，
把一份**已经停止演进的状态机**变成了跨仓运行时依赖：govrule 不更新，
这边就永远推不动；CI 还要额外要求 govrule venv 可达。Fowler 的
「Publish as little as you can as late as you can」说的正是这件事——
一旦把接口发布成依赖，就被锁进更慢的变更周期。

所以现在判定逻辑**内嵌**：档位、sha256 稳定分桶、drop-to-0 熔断线、
反向影子方向都在本文件；状态真身 `config/rollout.yml`、并发锁、CLI 也都在本仓。
一处实现，没有两份漂移。

状态归属仍守得住：agent.contract.yml 的 owns 含「装配」，forbids 是
「判据解释 / 机器事实 / 能力实现」；比例状态是装配状态，不是机器事实，
也不是被治理仓的门禁判据——本仓的状态机只回答「这一档放给谁」。
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import errno
import hashlib
import json
import os
import re
import sys
import time as _time
from dataclasses import dataclass
from pathlib import Path

#: 配置 schema 版本。字段结构变了必须升版本；版本不符报错而不是静默降级
#: （否则「5% 放量」被读成 0%，等于悄悄关掉灰度却无人知晓）。
ROLLOUT_CONFIG_VERSION = 1
DEFAULT_ROLLOUT_CONFIG = "config/rollout.yml"

EXIT_BLOCKING = 1
EXIT_TOOL_ERROR = 2
EXIT_OK = 0

# --- 状态机判定语义（内嵌，不再跨仓调用） ------------------------------------
#: 比例阶梯：顺序即推进顺序，不得跳档（LaunchDarkly progressive rollout 口径）。
ROLLOUT_STEPS = (1, 5, 10, 25, 50, 100)

#: 参照侧 void 率熔断线。任一触发先降到 0 再诊断，禁止「先看看再说」。
VOID_GUARD_THRESHOLD = 0.20


def _bucket(rule: str, actor: str) -> int:
    """稳定分桶 0..99。

    用 sha256 而非内置 hash：内置 hash 带随机种子，跨进程不稳定——
    同一 actor 两次运行落到不同桶，等于没有 sticky 会话。
    """
    digest = hashlib.sha256(f"{rule}\x00{actor}".encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % 100


def in_rollout(rule: str, actor: str, percent: int) -> bool:
    """这个 actor 是否归新实现掌权。0% 全员影子 / 100% 全员掌权。"""
    if percent <= 0:
        return False
    if percent >= 100:
        return True
    return _bucket(rule, actor) < percent


def next_step(percent: int) -> int:
    """推进到下一档；已到 100% 封顶不再升。"""
    for step in ROLLOUT_STEPS:
        if step > percent:
            return step
    return 100


def guard_action(percent: int, *, new_divergence: bool = False,
                 void_rate: float = 0.0, ref_unavailable: bool = False) -> int:
    """指标触发的降比例判定：任一信号成立 → 0，否则保持。"""
    if ref_unavailable or new_divergence or void_rate > VOID_GUARD_THRESHOLD:
        return 0
    return percent


def guard_reasons(*, new_divergence: bool = False,
                  void_rate: float = 0.0,
                  ref_unavailable: bool = False) -> list[str]:
    """审计理由串——与实际判定同源，不在别处另拼阈值文案。"""
    out: list[str] = []
    if ref_unavailable:
        out.append("ref_unavailable")
    if new_divergence:
        out.append("new_divergence")
    if void_rate > VOID_GUARD_THRESHOLD:
        out.append(f"void_rate={void_rate:.2f}>{VOID_GUARD_THRESHOLD:.2f}")
    return out


def reverse_pair(direction: str, rule: str) -> dict[str, str] | None:
    """是否跑反向影子；forward 返回 None，reverse 明确写出谁是 control。"""
    if direction != "reverse":
        return None
    return {"control": "dsl", "candidate": "ref", "rule": rule}


# --- 状态文件读写（专用解析器，不引 PyYAML、不复制别仓解析器） ----------------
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
    """只读本仓写出的固定两层映射；不认识的键/缩进一律报错，不猜。"""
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


def advance(path: Path, rule: str, *, now: str = "") -> RolloutState:
    """PROMOTE 后升一档；档位序列在本文件内嵌定义。"""
    stamp = now or _now_iso()

    def _mutate(states: dict[str, RolloutState]) -> RolloutState:
        st = states.get(rule, RolloutState(rule=rule))
        st.percent = next_step(st.percent)
        st.last_step_at = stamp
        st.updated_at = stamp
        st.guard_reason = ""
        return st

    return update_state(path, rule, _mutate, now=now)


def apply_guard(path: Path, rule: str, *, new_divergence: bool = False,
                void_rate: float = 0.0, ref_unavailable: bool = False,
                now: str = "") -> tuple[RolloutState, bool]:
    """指标守卫：任一触发 → 落盘 0% + 审计原因；理由串与判定同源。"""
    def _mutate(states: dict[str, RolloutState]) -> RolloutState:
        st = states.get(rule, RolloutState(rule=rule))
        reasons = guard_reasons(new_divergence=new_divergence,
                                void_rate=void_rate, ref_unavailable=ref_unavailable)
        if reasons:
            before = st.percent
            st.percent = guard_action(st.percent, new_divergence=new_divergence,
                                      void_rate=void_rate, ref_unavailable=ref_unavailable)
            st.guard_reason = ";".join(reasons)
            st.updated_at = now or _now_iso()
            apply_guard.changed = before != st.percent
        else:
            apply_guard.changed = False
        return st

    st = update_state(path, rule, _mutate, now=now)
    return st, apply_guard.changed


def enable_reverse(path: Path, rule: str, *, now: str = "") -> RolloutState:
    """切换完成进入反向影子：方向语义在本文件内嵌定义。"""
    def _mutate(states: dict[str, RolloutState]) -> RolloutState:
        st = states.get(rule, RolloutState(rule=rule))
        st.direction = "reverse"
        st.updated_at = now or _now_iso()
        return st

    return update_state(path, rule, _mutate, now=now)


def validate(path: Path) -> tuple[bool, list[str]]:
    """机检状态文件：档位/方向合法——档位序列来自本文件，不再跨仓取。"""
    try:
        states = load_state(path)
    except (ValueError, OSError) as exc:
        return False, [f"解析失败：{exc}"]
    problems: list[str] = []
    for rid, st in states.items():
        if st.percent not in ROLLOUT_STEPS and st.percent != 0:
            problems.append(f"{rid}: percent {st.percent} 不在档位序列 {ROLLOUT_STEPS}")
        if st.direction not in ("forward", "reverse"):
            problems.append(f"{rid}: direction {st.direction!r} 非法")
    return not problems, problems


# --- CLI ---------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent rollout",
                                 description="掌权比例状态机（判定/状态/锁全内嵌，无跨仓依赖）")
    ap.add_argument("--config", type=Path, default=Path(DEFAULT_ROLLOUT_CONFIG))
    ap.add_argument("action", nargs="?", default="validate",
                    choices=["show", "advance", "guard", "reverse", "validate"])
    ap.add_argument("--rule", help="被掌权的 rule_id（validate 不需要）")
    ap.add_argument("--new-divergence", action="store_true")
    ap.add_argument("--void-rate", type=float, default=0.0)
    ap.add_argument("--ref-unavailable", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    cfg = args.config
    if args.action == "validate":
        ok, problems = validate(cfg)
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
            st = advance(cfg, args.rule)
            print(f"{args.rule}: {st.percent}% (stepped up, direction={st.direction})")
            return EXIT_OK
        if args.action == "reverse":
            st = enable_reverse(cfg, args.rule)
            print(f"{args.rule}: reverse shadow {reverse_pair(st.direction, st.rule)}")
            return EXIT_OK
        st, changed = apply_guard(cfg, args.rule,
                                  new_divergence=args.new_divergence,
                                  void_rate=args.void_rate,
                                  ref_unavailable=args.ref_unavailable)
        if changed:
            print(f"GUARD {args.rule}: drop-to-0%  reason={st.guard_reason} at={st.updated_at}")
            return EXIT_BLOCKING
        print(f"GUARD {args.rule}: 指标正常，保持 {st.percent}%")
        return EXIT_OK
    except (OSError, ValueError) as exc:
        print(f"ROLLOUT FAIL: {exc}", file=sys.stderr)
        return EXIT_TOOL_ERROR
