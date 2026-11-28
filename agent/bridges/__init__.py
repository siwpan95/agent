"""桥接层：**唯一**读被治理仓的地方。

superengine 的纪律：唯一 import 三仓的地方是 bridges/，且只经友好接口。
这里的「友好接口」是各仓根下的 agent.contract.yml，不读源码、不解析内部结构。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

CONTRACT = "agent.contract.yml"


def read_contract(repo_root: Path) -> dict:
    """读一个仓的入口契约。解析失败抛 ValueError——装配期失败好过运行期猜。"""
    path = Path(repo_root) / CONTRACT
    if not path.is_file():
        raise FileNotFoundError(f"缺 {CONTRACT}：{path}")
    text = path.read_text(encoding="utf-8")
    try:
        import yaml
        data = yaml.safe_load(text) or {}
    except ImportError:                                # 零依赖降级：契约是扁平 key: value
        data = {}
        for line in text.splitlines():
            if not line.strip() or line.lstrip().startswith("#") or ":" not in line:
                continue
            k, v = line.split(":", 1)
            v = v.strip().strip('"').strip("'")
            if v:
                data[k.strip()] = v
    if not isinstance(data, dict):
        raise ValueError(f"{path} 不是键值映射")
    return data


def _python(repo_root: Path) -> str:
    """优先用该仓自己的 venv 解释器；没有就退回当前解释器。"""
    for rel in ("Scripts/python.exe", "bin/python"):
        cand = Path(repo_root) / ".venv" / rel
        if cand.is_file():
            return str(cand)
    return sys.executable


def judge_via_govrule(govrule_repo: Path, repo_root: Path) -> dict:
    """**委派** govrule 判契约：判据只有一份，agent 不自己实现（A3）。

    agent 的定位是总入口——它靠 govrule 才能对全局起作用。所以「契约是否合规」
    这件事不在本仓判：只调 `govrule run --rule agent.entrypoint`，读四值结论。
    govrule 不可达时**不假装通过**：ok=False + reason，让调用方看见「没判」。
    """
    rules = Path(govrule_repo) / "rules"
    if not rules.is_dir():
        return {"ok": False, "verdict": "unknown", "reason": f"govrule 不可达：缺 {rules}"}
    cmd = [_python(Path(govrule_repo)), "-m", "govrule", "run",
           "--rules", str(rules), "--root", str(repo_root),
           "--rule", "agent.entrypoint", "--quiet"]
    proc = subprocess.run(cmd, cwd=str(govrule_repo), capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    verdict = {0: "pass", 1: "fail", 3: "unknown"}.get(proc.returncode, "error")
    lines = [ln.strip() for ln in (proc.stdout or proc.stderr or "").splitlines() if ln.strip()]
    # 取带 verdict 的那一行（govrule 的汇总行），没有就退回最后一行——证据原样转述。
    detail = next((ln for ln in reversed(lines) if "verdict" in ln), lines[-1] if lines else "")
    return {
        "ok": proc.returncode == 0,
        "verdict": verdict,
        "reason": detail.lstrip("= ").strip() or f"govrule exit {proc.returncode}",
    }


def contract_state(repo_root: Path, govrule_repo: Path | None = None) -> dict:
    """读契约（用于展示 role/entry），**判定交给 govrule**。"""
    try:
        data = read_contract(repo_root)
    except Exception as exc:                           # noqa: BLE001
        return {"ok": False, "reason": str(exc)}
    if govrule_repo is None:
        return {"ok": False, "reason": "没给 govrule 仓路径，无法判定（不假装通过）",
                "contract": data}
    judged = judge_via_govrule(Path(govrule_repo), Path(repo_root))
    return {**judged, "contract": data}
