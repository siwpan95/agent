#!/usr/bin/env python
"""夜间影子编排（控制面）：夹具比对 → 按结果喂 agent rollout guard。

边界：本脚本住在 agent 仓（控制面），不解释门禁判据——
conformance / selftest 仍由 govrule 执行；**灰度状态机已全内嵌 agent**，
guard 不再跨仓调用。本脚本只做「观察 → 把信号喂给状态机」的编排。

rollout.yml 是 source of truth：脚本**不决定**比例，只把本轮观察
（有没有新分歧）交给 `agent rollout guard`，由守卫决定降不降。

为什么用 conformance 夹具而不是真实 fleet：CI 拿不到本地发布区；
「判据退步」这类触发信号在夹具上同样会出现。真实 fleet 的夜间扫描
仍留在本地（同一套 guard 入口，喂的是真实 void_rate / divergence）。
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

AGENT_ROOT = Path(__file__).resolve().parents[2]     # agent 仓根
REPOS = AGENT_ROOT.parent                            # 发布区根
GOVRULE = REPOS / "govrule"

# 环境绑定用例：这些 valid 用例断言的路径只存在于特定机器的文件系统上
# （g20 ownership 半边要求「路径在本机存在」）。在别的机器上它们必然红，
# 那是换机差异，不是判据退步——与 shadow-classes 的差异类同一性质。
# 判定条件是「断言的根路径在本机不存在」，不是硬编码机器名。
ENV_BOUND_CASES = {"g20-self-anchor-ok-byname", "g20-self-anchor-ok-byhost"}
# 他机（SIWPAN）发布区根由环境变量描述，不在源码里写死盘符（g01 铁律）：
# SIWPAN 侧 nightly 设 AGENT_ENV_BOUND_ROOT=<其发布区根>；未设的机器视为
# 「本机没有那块盘」——判定条件是「断言的根路径在本机不存在」，不是硬编码机器名。
ENV_BOUND_ROOT_ENV = "AGENT_ENV_BOUND_ROOT"
ENV_BOUND_ROOT: str | None = os.environ.get(ENV_BOUND_ROOT_ENV)
ENV_BOUND_ROOT_PRESENT = ENV_BOUND_ROOT is not None and Path(ENV_BOUND_ROOT).exists()
STEPS: list[tuple[str, list[str]]] = [
    ("conformance", [sys.executable, "-m", "govrule", "conformance",
                     "--suite", "conformance", "--rules", "rules"]),
    ("selftest", [sys.executable, "-m", "govrule", "selftest",
                  "--cases", "selftest/cases.yml"]),
]


def _govrule_python() -> str:
    """优先 govrule 仓内 venv，退回当前解释器（与 agent 其它桥接同一口径）。"""
    for rel in ("Scripts/python.exe", "bin/python"):
        cand = GOVRULE / ".venv" / rel
        if cand.is_file():
            return str(cand)
    return sys.executable


def main() -> int:
    failures: dict[str, int] = {}
    env_bound_only = False
    py = _govrule_python()
    for name, argv in STEPS:
        cmd = [py] + argv
        proc = subprocess.run(cmd, cwd=str(GOVRULE), capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        if name == "selftest" and proc.returncode not in (0,):
            failed_ids = set(re.findall(r"FAIL\s+(\S+)", proc.stdout or ""))
            if failed_ids and failed_ids <= ENV_BOUND_CASES and not ENV_BOUND_ROOT_PRESENT:
                # 全部失败都落在环境绑定用例上，且本机确实没有那块盘：
                # 判「换机差异」，不算新分歧——否则夜里必红，守卫永远触发。
                print("== [env-bound] selftest 失败全部属于环境绑定用例"
                      f"（{ENV_BOUND_ROOT or ENV_BOUND_ROOT_ENV + ' 未设'} 不在本机），不计入分歧")
                env_bound_only = True
                proc = subprocess.CompletedProcess(cmd, 0, stdout=proc.stdout,
                                                   stderr=proc.stderr)
        failures[name] = proc.returncode
        tail = (proc.stdout or "").strip().splitlines()[-3:]
        for line in tail:
            print(f"  [{name}] {line}")
        print(f"== {name}: exit {proc.returncode}")

    new_divergence = any(rc != 0 for rc in failures.values())
    if new_divergence:
        print("== 观察到分歧（夹具退出非 0）→ guard 输入 new_divergence=True")

    # 状态机全内嵌在 agent/rollout.py，不依赖 govrule 可达性。
    from agent import rollout as control          # noqa: PLC0415
    cfg = AGENT_ROOT / control.DEFAULT_ROLLOUT_CONFIG
    states = control.load_state(cfg)
    active = [r for r, st in states.items() if st.percent > 0]
    if not active:
        print("== 全员 0%（影子态）：无需 guard")
        return 1 if new_divergence else 0

    rc = 0
    for rule in active:
        cmd = [sys.executable, "-m", "agent", "rollout", "guard",
               "--config", str(cfg), "--rule", rule]
        if new_divergence:
            cmd.append("--new-divergence")
        proc = subprocess.run(cmd, cwd=str(AGENT_ROOT), capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
        print((proc.stdout or proc.stderr or "").strip())
        if proc.returncode != 0:
            rc = proc.returncode
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
