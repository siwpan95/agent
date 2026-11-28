"""桥接层：**唯一**读被治理仓的地方。

superengine 的纪律：唯一 import 三仓的地方是 bridges/，且只经友好接口。
这里的「友好接口」是各仓根下的 agent.contract.yml，不读源码、不解析内部结构。
"""

from __future__ import annotations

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


def contract_state(repo_root: Path) -> dict:
    try:
        data = read_contract(repo_root)
    except Exception as exc:                           # noqa: BLE001
        return {"ok": False, "reason": str(exc)}
    problems = [k for k in ("schema", "repo", "role", "entrypoint", "controlled_by")
                if not data.get(k)]
    if data.get("controlled_by") != "agent":
        problems.append("controlled_by!=agent")
    return {"ok": not problems, "problems": problems, "contract": data}
