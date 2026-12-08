"""任务编排器（控制面）：把多步工作变成可对账、可恢复、可围栏的一等对象。

设计边界
--------
- 这是 **orchestration primitive**，不是 LLM runtime、不是 CI 服务器、不是命令执行器。
- 本模块只做四件事：任务账本、租约围栏、未知结果阻断、恢复对账。
- 真正执行仍走四仓已有能力（`capabilities.yml` 的 `probe` / `--help`）；编排器不重复实现能力。
- 不自动重放：外部动作一旦启动而没有 durable 结果，恢复时必须人工裁决。

业界依据（2026-12-02 联网调研）
-------------------------------
- Lease + fencing token：租约到期后必须由递增 fencing token 拒绝旧 worker 的迟到写入。
- UNKNOWN 不是失败更不是成功：外部成功但本地落库前崩溃时，自动重试会造成重复副作用。
- Event ledger：任务状态由追加事件派生，撕裂尾部只能截断，不能解释成完成。
- Close-out contract：终态必须由显式事件落定；没有终态就不算结束。

XJ380 / OpenXJ380 只借“阶段化装配 + 逐段 fail-stop + outcome_unknown”的语义；
XJ380 是 XINGJI Studios 的操作系统项目，OpenXJ380 是其开源内核版本，与四仓无代码复用关系。
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import os
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .roots import DATA_ROOT

TASK_SCHEMA = "agent/task/v1"
EVENT_SCHEMA = "agent/task-event/v1"
DEFAULT_TASKS_ROOT = DATA_ROOT / ".tasks"

EXIT_OK = 0
EXIT_BLOCKING = 1
EXIT_TOOL_ERROR = 2

ACTIVE_STATES = {"open", "running", "waiting"}
TERMINAL_STATES = {"completed", "failed", "cancelled", "blocked", "quarantined"}
SAFE_TO_REPEAT = {"read-only", "probe", "check"}


class TaskError(RuntimeError):
    """任务账本或契约错误（退出码 2）。"""


class TaskOwned(TaskError):
    """任务仍被活着的 owner 持有。"""


class TaskInvalid(TaskError):
    """plan / event 不合法。"""


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def _sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical(obj: dict) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def owner_alive(pid: int) -> bool:
    """PID 存活判定；EPERM 视为存活（不确定时绝不接管）。"""
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return True


@dataclass(frozen=True)
class Step:
    id: str
    capability: str
    reason: str
    mode: str = "write"

    @classmethod
    def from_dict(cls, raw: Any) -> "Step":
        if not isinstance(raw, dict):
            raise TaskInvalid("step 必须是对象")
        sid = str(raw.get("id") or "")
        cap = str(raw.get("capability") or "")
        reason = str(raw.get("reason") or "")
        mode = str(raw.get("mode") or "write")
        if not sid or len(sid) > 80 or any(ch not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for ch in sid):
            raise TaskInvalid(f"非法 step id：{sid!r}")
        if not cap or len(cap) > 160:
            raise TaskInvalid(f"非法 capability：{cap!r}")
        if len(reason) < 4 or len(reason) > 600:
            raise TaskInvalid(f"step {sid} 的 reason 必须 4–600 字符")
        if mode not in ("read-only", "probe", "check", "write"):
            raise TaskInvalid(f"step {sid} 的 mode 非法：{mode!r}")
        return cls(sid, cap, reason, mode)

    def as_dict(self) -> dict:
        return {"id": self.id, "capability": self.capability,
                "reason": self.reason, "mode": self.mode}


class TaskStore:
    """JSONL 事件账本；状态从事件派生，不另写一份可变真相。"""

    def __init__(self, root: Path | None = None):
        self.root = Path(root or DEFAULT_TASKS_ROOT)
        self.root.mkdir(parents=True, exist_ok=True)

    def _task_dir(self, task_id: str) -> Path:
        if not task_id or any(ch not in "abcdefghijklmnopqrstuvwxyz0123456789-_" for ch in task_id):
            raise TaskInvalid(f"非法 task id：{task_id!r}")
        return self.root / task_id

    def _paths(self, task_id: str) -> tuple[Path, Path]:
        d = self._task_dir(task_id)
        return d / "events.jsonl", d / "owner.json"

    def _read_events(self, task_id: str) -> list[dict]:
        path, _ = self._paths(task_id)
        if not path.is_file():
            raise TaskError(f"任务不存在：{task_id}")
        out: list[dict] = []
        previous = ""
        for raw in path.read_text(encoding="utf-8").splitlines():
            if not raw.strip():
                continue
            try:
                event = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise TaskInvalid(f"任务 {task_id} 事件账本解析失败：{exc}") from exc
            if event.get("schema") != EVENT_SCHEMA:
                raise TaskInvalid(f"任务 {task_id} 事件 schema 不识别")
            if event.get("seq") != len(out) + 1 or event.get("previous") != previous:
                raise TaskInvalid(f"任务 {task_id} 事件链断裂（seq={event.get('seq')}）")
            payload = {k: v for k, v in event.items() if k != "hash"}
            if event.get("hash") != _sha(_canonical(payload)):
                raise TaskInvalid(f"任务 {task_id} 事件哈希不符（seq={event.get('seq')}）")
            previous = event["hash"]
            out.append(event)
        return out

    def _append(self, task_id: str, typ: str, data: dict, *, lease: int,
                fsync: Callable[[int], None] | None = None) -> dict:
        d = self._task_dir(task_id)
        d.mkdir(parents=True, exist_ok=True)
        events, owner_path = self._paths(task_id)
        if lease <= 0:
            raise TaskInvalid("所有状态变更都必须带 lease")
        owner = self._load_owner(task_id)
        if owner and int(owner.get("lease") or 0) != lease:
            raise TaskOwned(f"fencing 拒绝：当前 lease={owner.get('lease')}，提交 lease={lease}")
        seen = self._read_events(task_id) if events.is_file() else []
        previous = seen[-1]["hash"] if seen else ""
        event = {
            "schema": EVENT_SCHEMA,
            "seq": len(seen) + 1,
            "previous": previous,
            "at": _now(),
            "task_id": task_id,
            "type": typ,
            "lease": lease,
            "data": data,
        }
        event["hash"] = _sha(_canonical(event))
        line = _canonical(event) + "\n"
        with events.open("a", encoding="utf-8", newline="") as fh:
            fh.write(line)
            fh.flush()
            if fsync is None:
                os.fsync(fh.fileno())
            else:
                fsync(fh.fileno())
        return event

    def _load_owner(self, task_id: str) -> dict | None:
        _, path = self._paths(task_id)
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) and data.get("schema") == "agent/task-lease/v1" else None

    def acquire(self, task_id: str, *, force: bool = False) -> dict:
        """取得/接管租约。接管返回新 lease（fencing token），旧 lease 自动失效。"""
        events_path, _ = self._paths(task_id)
        seen = self._read_events(task_id) if events_path.is_file() else []
        last_lease = max((int(ev.get("lease") or 0) for ev in seen), default=0)
        owner = self._load_owner(task_id)
        if owner:
            pid = int(owner.get("pid") or 0)
            if not force and pid > 0 and owner_alive(pid):
                raise TaskOwned(f"任务 {task_id} 被 pid={pid} 持有；不要双写")
            lease = max(last_lease, int(owner.get("lease") or 0)) + 1
        else:
            # owner 释放后仍从事件账本续号，保证 fencing token 单调，旧 lease 永不复活。
            lease = last_lease + 1
        record = {
            "schema": "agent/task-lease/v1",
            "task_id": task_id,
            "lease": lease,
            "pid": os.getpid(),
            "instance": uuid.uuid4().hex,
            "acquired_at": _now(),
        }
        _, owner_path = self._paths(task_id)
        owner_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = owner_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, owner_path)
        self._append(task_id, "lease_acquired",
                     {"lease": lease, "pid": record["pid"], "instance": record["instance"]},
                     lease=lease)
        return record

    def release(self, task_id: str, *, lease: int) -> None:
        owner = self._load_owner(task_id)
        if owner and int(owner.get("lease") or 0) == lease:
            _, owner_path = self._paths(task_id)
            try:
                owner_path.unlink()
            except FileNotFoundError:
                pass

    def open(self, plan: dict, *, task_id: str | None = None) -> dict:
        if not isinstance(plan, dict) or plan.get("schema") != TASK_SCHEMA:
            raise TaskInvalid(f"plan schema 必须是 {TASK_SCHEMA}")
        objective = str(plan.get("objective") or "")
        if len(objective) < 4 or len(objective) > 1000:
            raise TaskInvalid("objective 必须 4–1000 字符")
        raw_steps = plan.get("steps") or []
        if not isinstance(raw_steps, list) or not raw_steps:
            raise TaskInvalid("steps 必须是非空数组")
        steps = [Step.from_dict(s).as_dict() for s in raw_steps]
        if len({s["id"] for s in steps}) != len(steps):
            raise TaskInvalid("step id 必须唯一")
        # id 必须过 `_task_dir` 的小写校验；`%Y%m%dT%H%M%SZ` 会带大写 T/Z，
        # 于是自动生成的 id 自己判自己非法（2026-12-09 实跑 `task open` 首条就撞上）。
        tid = task_id or (_dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                          + "-" + uuid.uuid4().hex[:6]).lower()
        d = self._task_dir(tid)
        if d.exists():
            raise TaskInvalid(f"任务已存在：{tid}")
        d.mkdir(parents=True)
        spec = {"schema": TASK_SCHEMA, "objective": objective, "steps": steps, "created_at": _now()}
        lease = self.acquire(tid)["lease"]
        try:
            self._append(tid, "task_opened", spec, lease=lease)
            self._append(tid, "state_changed", {"state": "open", "reason": "task opened"}, lease=lease)
        finally:
            self.release(tid, lease=lease)
        return {"task_id": tid, "spec": spec}

    def _state(self, task_id: str) -> dict:
        events = self._read_events(task_id)
        spec: dict | None = None
        state = "open"
        steps: dict[str, dict] = {}
        for ev in events:
            typ, data = ev["type"], ev.get("data") or {}
            if typ == "task_opened":
                spec = data
                steps = {s["id"]: {"id": s["id"], "capability": s["capability"],
                                   "reason": s["reason"], "mode": s.get("mode", "write"),
                                   "state": "pending", "result": "", "unknown": False}
                         for s in data.get("steps") or []}
            elif typ == "state_changed" and data.get("state"):
                state = str(data["state"])
            elif typ == "step_started" and data.get("step_id") in steps:
                steps[data["step_id"]].update(state="running", result="", unknown=False)
            elif typ == "step_finished" and data.get("step_id") in steps:
                steps[data["step_id"]].update(state="finished",
                                              result=str(data.get("result") or ""), unknown=False)
            elif typ == "step_failed" and data.get("step_id") in steps:
                steps[data["step_id"]].update(state="failed",
                                              result=str(data.get("reason") or ""), unknown=False)
            elif typ == "outcome_unknown" and data.get("step_id") in steps:
                steps[data["step_id"]].update(state="blocked", unknown=True,
                                              result=str(data.get("reason") or "outcome unknown"))
            elif typ == "quarantined" and data.get("step_id") in steps:
                steps[data["step_id"]].update(state="quarantined", unknown=True,
                                              result=str(data.get("reason") or "quarantined"))
            elif typ == "reconciled" and data.get("step_id") in steps:
                if data.get("retryable") is True:
                    steps[data["step_id"]].update(state="pending", unknown=False,
                                                  result=str(data.get("reason") or "safe retry"))
                else:
                    steps[data["step_id"]].update(state="blocked", unknown=True,
                                                  result=str(data.get("reason") or "reconciled"))
        if spec is None:
            raise TaskInvalid(f"任务 {task_id} 缺 task_opened 事件")
        unknown = [sid for sid, s in steps.items() if s.get("unknown")]
        failed = [sid for sid, s in steps.items() if s.get("state") == "failed"]
        quarantined = [sid for sid, s in steps.items() if s.get("state") == "quarantined"]
        pending = [sid for sid, s in steps.items() if s.get("state") in ("pending", "running")]
        if state == "quarantined" or quarantined:
            derived = "quarantined"
        elif unknown or failed or state == "blocked":
            derived = "blocked"
        else:
            derived = "completed" if not pending and state not in TERMINAL_STATES else state
        return {"task_id": task_id, "schema": TASK_SCHEMA, "state": derived,
                "objective": spec.get("objective", ""), "steps": steps,
                "unknown_steps": unknown, "failed_steps": failed,
                "quarantined_steps": quarantined, "pending_steps": pending,
                "events": len(events), "lease": (self._load_owner(task_id) or {}).get("lease")}

    def status(self, task_id: str) -> dict:
        return self._state(task_id)

    def list(self) -> list[dict]:
        out = []
        for d in sorted(self.root.iterdir()):
            if not d.is_dir() or not (d / "events.jsonl").is_file():
                continue
            try:
                out.append(self._state(d.name))
            except (TaskError, TaskInvalid):
                continue
        return out

    def start(self, task_id: str, step_id: str, *, lease: int) -> dict:
        st = self._state(task_id)
        if step_id not in st["steps"]:
            raise TaskInvalid(f"未知 step：{step_id}")
        step = st["steps"][step_id]
        if step["state"] != "pending":
            raise TaskInvalid(f"step {step_id} 当前 {step['state']}，不能重复启动")
        if st["unknown_steps"]:
            raise TaskInvalid(f"任务仍有 outcome_unknown：{','.join(st['unknown_steps'])}；先裁决")
        self._append(task_id, "step_started", {"step_id": step_id, "capability": step["capability"]}, lease=lease)
        self._append(task_id, "state_changed", {"state": "running", "step_id": step_id}, lease=lease)
        return self.status(task_id)

    def finish(self, task_id: str, step_id: str, *, lease: int,
               ok: bool, result: str = "", reason: str = "") -> dict:
        st = self._state(task_id)
        if step_id not in st["steps"]:
            raise TaskInvalid(f"未知 step：{step_id}")
        if st["steps"][step_id]["state"] != "running":
            raise TaskInvalid(f"step {step_id} 未处于 running")
        if ok:
            self._append(task_id, "step_finished", {"step_id": step_id, "result": result[:4000]}, lease=lease)
        else:
            if len(reason) < 4:
                raise TaskInvalid("失败必须给 reason（至少 4 字符）")
            self._append(task_id, "step_failed", {"step_id": step_id, "reason": reason[:2000]}, lease=lease)
        self._append(task_id, "state_changed",
                     {"state": "running" if ok else "blocked", "step_id": step_id}, lease=lease)
        return self.status(task_id)

    def reconcile(self, task_id: str, *, lease: int, decision: str = "unknown",
                  reason: str = "") -> dict:
        if decision not in ("unknown", "safe-retry", "quarantine"):
            raise TaskInvalid("decision 必须是 unknown / safe-retry / quarantine")
        st = self._state(task_id)
        started = [sid for sid, s in st["steps"].items() if s["state"] == "running"]
        if not started:
            return st
        if decision == "unknown":
            for sid in started:
                if st["steps"][sid]["mode"] not in SAFE_TO_REPEAT:
                    self._append(task_id, "outcome_unknown",
                                 {"step_id": sid, "reason": "started without durable result"}, lease=lease)
            self._append(task_id, "state_changed", {"state": "blocked", "reason": "unknown outcomes"}, lease=lease)
        elif decision == "quarantine":
            if len(reason) < 4:
                raise TaskInvalid("quarantine 必须给 reason（至少 4 字符）")
            for sid in started:
                self._append(task_id, "quarantined",
                             {"step_id": sid, "reason": reason[:2000]}, lease=lease)
            self._append(task_id, "state_changed",
                         {"state": "quarantined", "reason": reason[:2000]}, lease=lease)
        else:
            for sid in started:
                step = st["steps"][sid]
                if step["mode"] not in SAFE_TO_REPEAT:
                    raise TaskInvalid(f"step {sid} mode={step['mode']}，不允许 safe-retry")
                self._append(task_id, "reconciled",
                             {"step_id": sid, "retryable": True,
                              "reason": "read-only/probe outcome treated as cancelled"},
                             lease=lease)
            self._append(task_id, "state_changed", {"state": "open", "reason": "safe steps reconciled"}, lease=lease)
        return self.status(task_id)


def _parse_plan(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TaskInvalid(f"读 plan 失败：{exc}") from exc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent task", description="任务编排器：账本 + 租约 + 未知结果阻断")
    ap.add_argument("--root", type=Path, default=DEFAULT_TASKS_ROOT, help="任务账本目录")
    sub = ap.add_subparsers(dest="action", required=True)

    op = sub.add_parser("open", help="从 JSON plan 创建任务")
    op.add_argument("--json", action="store_true")
    op.add_argument("--plan", type=Path, required=True)
    op.add_argument("--id", default="")

    sp = sub.add_parser("status", help="查看任务状态")
    sp.add_argument("--json", action="store_true")
    sp.add_argument("--id", required=True)

    lp = sub.add_parser("list", help="列出任务摘要")
    lp.add_argument("--json", action="store_true")

    for name in ("acquire", "start", "finish", "reconcile", "release"):
        p = sub.add_parser(name)
        p.add_argument("--json", action="store_true")
        p.add_argument("--id", required=True)
        p.add_argument("--lease", type=int, default=0)
        if name in ("start", "finish"):
            p.add_argument("--step", required=True)
        if name == "finish":
            g = p.add_mutually_exclusive_group(required=True)
            g.add_argument("--ok", action="store_true")
            g.add_argument("--fail", action="store_true")
            p.add_argument("--result", default="")
            p.add_argument("--reason", default="")
        if name == "reconcile":
            p.add_argument("--decision", choices=["unknown", "safe-retry", "quarantine"],
                           default="unknown")

    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    store = TaskStore(args.root)

    try:
        if args.action == "open":
            out = store.open(_parse_plan(args.plan), task_id=args.id or None)
        elif args.action == "status":
            out = store.status(args.id)
        elif args.action == "list":
            out = {"tasks": store.list()}
        elif args.action == "acquire":
            out = store.acquire(args.id, force=False)
        elif args.action == "release":
            store.release(args.id, lease=args.lease)
            out = {"task_id": args.id, "released": True}
        elif args.action == "start":
            out = store.start(args.id, args.step, lease=args.lease)
        elif args.action == "finish":
            out = store.finish(args.id, args.step, lease=args.lease,
                               ok=args.ok, result=args.result, reason=args.reason)
        elif args.action == "reconcile":
            out = store.reconcile(args.id, lease=args.lease, decision=args.decision,
                                  reason=args.reason)
        else:  # pragma: no cover
            raise TaskInvalid(f"未知 action：{args.action}")
    except (TaskError, TaskInvalid) as exc:
        print(f"TASK ERROR: {exc}", file=sys.stderr)
        return EXIT_TOOL_ERROR

    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        if args.action == "list":
            rows = out["tasks"]
            print(f"tasks {len(rows)}")
            for row in rows:
                print(f"  {row['task_id']:<24} {row['state']:<10} {row['objective'][:60]}")
        elif args.action == "status":
            print(f"{out['task_id']} state={out['state']} objective={out['objective']}")
            for sid, step in out["steps"].items():
                print(f"  {sid:<20} {step['state']:<10} {step['capability']}")
            if out["unknown_steps"]:
                print("  UNKNOWN: " + ",".join(out["unknown_steps"]))
        else:
            print(json.dumps(out, ensure_ascii=False, sort_keys=True))
    return EXIT_OK if not isinstance(out, dict) or out.get("state") not in ("blocked", "failed") else EXIT_BLOCKING
