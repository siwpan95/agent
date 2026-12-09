"""按任务账本逐步补齐 9 仓 CLI，每步执行 + 验证 + 回写（一次性驱动）。

为什么用脚本而不是手敲：9 步 × 4 条命令，手敲必然漏回写；
而"回写"正是这次要验证的能力——每步都必须 finish 带 result，不能只跑不记。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

REPOS = Path(os.environ.get("AGENT_REPOS_ROOT", Path(__file__).resolve().parents[2]))
AGENT = REPOS / "agent"
PY_AGENT = AGENT / ".venv" / "Scripts" / "python.exe"
PY_ALLIN = REPOS / "allin" / ".venv" / "Scripts" / "python.exe"
TID = sys.argv[1] if len(sys.argv) > 1 else ""

STEPS = [
    ("ai-dacao-archive", "ai-dacao-archive"),
    ("ai-dacao-dnd", "ai-dacao-dnd"),
    ("ai-dacao-shushan", "ai-dacao-shushan"),
    ("allin-pkm", "allin-PKM"),
    ("dict-scene-engine", "dict-scene-engine"),
    ("docx-converter", "docx-converter"),
    ("four-repo-env", "four-repo-env"),
    ("particlefx", "particlefx"),
    ("worldwright", "worldwright"),
]


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **kw)


def task(*args: str) -> dict:
    p = run([str(PY_AGENT), "-m", "agent", "task", *args], cwd=str(AGENT))
    if p.returncode != 0:
        raise RuntimeError(f"task {' '.join(args)} 失败：{(p.stdout + p.stderr)[-400:]}")
    text = p.stdout.strip()
    return json.loads(text) if text.startswith("{") else {"raw": text}


def main() -> int:
    if not TID:
        print("用法：run_cli_rollout.py <task_id>")
        return 2
    # 已 finished 的 step 不再重跑（状态机拒绝重复启动，且重跑会覆盖真实回写）。
    state = task("status", "--id", TID, "--json")
    done = {sid for sid, s in (state.get("steps") or {}).items()
            if (s or {}).get("state") == "finished"}
    if done:
        print(f"跳过已完成：{', '.join(sorted(done))}\n")

    results = []
    for step_id, repo_name in STEPS:
        if step_id in done:
            results.append({"step": step_id, "skipped": True})
            continue
        repo = REPOS / repo_name
        if not repo.is_dir():
            results.append({"step": step_id, "ok": False, "why": "仓不存在"})
            continue
        lease = task("acquire", "--id", TID)["lease"]
        body = {"repo": repo_name, "cli_written": False, "cli_bytes": 0,
                "info_ok": False, "info_head": "", "apply_rc": None}
        try:
            task("start", "--id", TID, "--step", step_id, "--lease", str(lease))

            apply = run([str(PY_ALLIN), "tools/publish_area_cli.py",
                         "--repos-root", str(REPOS), "--apply", "--only", repo_name],
                        cwd=str(REPOS / "allin"))
            cli = repo / "cli.py"
            info_ok, info_detail = False, ""
            if cli.is_file():
                info = run([str(PY_ALLIN), "cli.py", "info"], cwd=str(repo))
                info_ok = info.returncode == 0 and info.stdout.strip().startswith("{")
                info_detail = (info.stdout or info.stderr).strip().splitlines()[0][:120] if (
                    info.stdout or info.stderr) else ""

            body.update({
                "cli_written": cli.is_file(),
                "cli_bytes": cli.stat().st_size if cli.is_file() else 0,
                "info_ok": info_ok,
                "info_head": info_detail,
                "apply_rc": apply.returncode,
            })
            task("finish", "--id", TID, "--step", step_id, "--lease", str(lease),
                 "--ok" if (cli.is_file() and info_ok) else "--fail",
                 "--result", json.dumps(body, ensure_ascii=False))
        finally:
            # finish 不释放租约（fencing token 要显式交回）；漏了这步下一个 step 会报「被持有」。
            try:
                task("release", "--id", TID, "--lease", str(lease))
            except RuntimeError as exc:
                print(f"  警告：释放租约失败 {exc}")
        results.append({"step": step_id, **body})
        print(f"{'OK ' if body['cli_written'] and info_ok else 'FAIL'} {repo_name:<20} "
              f"cli={body['cli_bytes']}B info={'可跑' if info_ok else '不可跑'}")

    ok = sum(1 for r in results if r.get("cli_written") and r.get("info_ok"))
    skipped = sum(1 for r in results if r.get("skipped"))
    print(f"\n合计 {ok}/{len(STEPS)} 仓补齐且 info 可跑")
    return 0 if (ok + skipped) == len(STEPS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
