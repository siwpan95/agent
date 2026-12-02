from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent.tasks import TaskInvalid, TaskOwned, TaskStore


PLAN = {
    "schema": "agent/task/v1",
    "objective": "完成一次四仓门禁编排",
    "steps": [
        {"id": "check", "capability": "agent/check", "reason": "先看四仓例行判据", "mode": "check"},
        {"id": "wire", "capability": "agent/wiring", "reason": "再核对接线方向", "mode": "write"},
    ],
}


def _plan(tmp_path: Path, data: dict | None = None) -> Path:
    p = tmp_path / "plan.json"
    p.write_text(json.dumps(data or PLAN, ensure_ascii=False), encoding="utf-8")
    return p


def test_open_status_and_event_chain(tmp_path: Path):
    store = TaskStore(tmp_path / "tasks")
    out = store.open(PLAN, task_id="task-1")
    assert out["task_id"] == "task-1"

    st = store.status("task-1")
    assert st["state"] == "open"
    assert st["objective"] == PLAN["objective"]
    assert list(st["steps"]) == ["check", "wire"]
    assert st["events"] >= 3


def test_lease_fencing_and_successful_closeout(tmp_path: Path):
    store = TaskStore(tmp_path / "tasks")
    tid = store.open(PLAN, task_id="task-2")["task_id"]

    lease1 = store.acquire(tid)["lease"]
    assert lease1 >= 2  # open 自身用 lease=1 写 task_opened
    with pytest.raises(TaskOwned):
        store.acquire(tid)

    store.start(tid, "check", lease=lease1)
    store.finish(tid, "check", lease=lease1, ok=True, result="pass")
    store.start(tid, "wire", lease=lease1)
    store.finish(tid, "wire", lease=lease1, ok=True, result="0 fail")
    store.release(tid, lease=lease1)

    lease2 = store.acquire(tid)["lease"]
    assert lease2 > lease1
    with pytest.raises(TaskInvalid):
        store.finish(tid, "check", lease=lease2, ok=True)

    st = store.status(tid)
    assert st["state"] == "completed"
    assert not st["pending_steps"]


def test_unknown_outcome_blocks_and_never_replays(tmp_path: Path):
    store = TaskStore(tmp_path / "tasks")
    tid = store.open(PLAN, task_id="task-3")["task_id"]

    lease = store.acquire(tid)["lease"]
    store.start(tid, "wire", lease=lease)
    store.release(tid, lease=lease)

    lease2 = store.acquire(tid)["lease"]
    st = store.reconcile(tid, lease=lease2, decision="unknown")
    assert st["state"] == "blocked"
    assert st["unknown_steps"] == ["wire"]

    with pytest.raises(TaskInvalid):
        store.start(tid, "wire", lease=lease2)


def test_safe_probe_can_be_reconciled_for_retry(tmp_path: Path):
    store = TaskStore(tmp_path / "tasks")
    tid = store.open(PLAN, task_id="task-4")["task_id"]
    lease = store.acquire(tid)["lease"]
    store.start(tid, "check", lease=lease)
    store.release(tid, lease=lease)

    lease2 = store.acquire(tid)["lease"]
    st = store.reconcile(tid, lease=lease2, decision="safe-retry")
    assert st["steps"]["check"]["state"] == "pending"
    assert st["unknown_steps"] == []


def test_quarantine_is_terminal_and_blocks_replay(tmp_path: Path):
    store = TaskStore(tmp_path / "tasks")
    tid = store.open(PLAN, task_id="task-q")["task_id"]
    lease = store.acquire(tid)["lease"]
    store.start(tid, "wire", lease=lease)
    store.release(tid, lease=lease)

    lease2 = store.acquire(tid)["lease"]
    st = store.reconcile(tid, lease=lease2, decision="quarantine",
                         reason="manual review required before any replay")
    assert st["state"] == "quarantined"
    assert st["quarantined_steps"] == ["wire"]
    with pytest.raises(TaskInvalid):
        store.start(tid, "wire", lease=lease2)


def test_tampered_event_is_rejected(tmp_path: Path):
    store = TaskStore(tmp_path / "tasks")
    tid = store.open(PLAN, task_id="task-5")["task_id"]
    path = tmp_path / "tasks" / tid / "events.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    event = json.loads(lines[-1])
    event["data"]["state"] = "completed"
    lines[-1] = json.dumps(event, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(TaskInvalid):
        store.status(tid)
