"""五仓入口统一收敛（SPEC-300 / P3）。

问题：五个仓的 `agent.contract.yml` 里 `entrypoint` 形态各异——
`python -m x ...` / `npm run x` / 内联 `python -c "..."` / 甚至一个 `.html` 文档路径。
人记不住，也没法用一个入口调起任意仓。

本模块做三件事，**不复制任何仓的能力**：

1. `load_contracts()` —— 读五仓契约（单层 key: value，零 YAML 依赖）。
2. `classify_entrypoint()` —— 把 entrypoint 字符串分类成「可转派的 argv」或「不可转派」。
3. `dispatch()` —— 可转派的：chdir 到目标仓、执行其 entrypoint 前缀 + 追加参数，
   **退出码原样透传**；不可转派的：明说原因与人工入口，不伪造成功。

纪律（承 agent 主仓边界）：
* 不持有事实：契约内容运行时读，不在本模块缓存取值。
* 不做判据：转派的退出码由目标仓定义，本模块只透传，不解释。
* 授权：转派一律不低于 L1（可能写盘/连远端）；本模块不代为确认 L2。
"""
from __future__ import annotations

import shlex
import subprocess
import sys
from pathlib import Path

MANAGED = ("agent", "allin", "allin-governance", "govrule", "allin-PKM")
CONTRACT = "agent.contract.yml"

# 转派白名单：只有这三类能自动转（argv 前缀明确、可在任意 cwd 复现）
DISPATCHABLE = {"python_module", "npm_run"}


def parse_contract(text: str) -> dict[str, str]:
    """解析单层 `key: value` 契约。忽略注释与空行，不处理嵌套。

    契约是受控子集（每行一个扁平键值），因此不需要 YAML 库——
    这也是与各仓 `agent.contract.yml` 既有格式一致的读法。
    """
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0].rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith((" ", "\t")):
            continue  # 嵌套/续行不属于扁平契约
        key, sep, val = line.partition(":")
        if not sep:
            continue
        out[key.strip()] = val.strip()
    return out


def load_contracts(repos_root: Path) -> list[dict]:
    """读五仓契约，返回逐仓条目（缺失/不可读都如实标注，不跳过）。"""
    rows: list[dict] = []
    for name in MANAGED:
        path = repos_root / name / CONTRACT
        if not path.is_file():
            rows.append({"repo": name, "ok": False, "reason": f"缺 {CONTRACT}"})
            continue
        try:
            data = parse_contract(path.read_text(encoding="utf-8", errors="replace"))
        except OSError as exc:
            rows.append({"repo": name, "ok": False, "reason": f"不可读：{exc}"})
            continue
        rows.append({"repo": name, "ok": True, "contract": data,
                     "root": repos_root / name})
    return rows


def classify_entrypoint(entrypoint: str) -> dict:
    """把 entrypoint 分类，供 dispatch 与 matrix 共用。

    返回 {kind, argv, reason}：
    * `python_module` / `npm_run` —— 可转派，argv 是前缀；
    * `python_inline` —— 内联 `-c`，**不可转派**（追加参数会破坏语义）；
    * `doc` —— 文档/HTML 路径，不可转派（人工或浏览器打开）；
    * `unknown` —— 认不出来，明说，不猜。
    """
    ep = (entrypoint or "").strip()
    if not ep:
        return {"kind": "unknown", "argv": [], "reason": "entrypoint 为空"}
    try:
        parts = shlex.split(ep, posix=False)
    except ValueError:
        return {"kind": "unknown", "argv": [], "reason": f"无法切分：{ep!r}"}
    is_python = bool(parts) and parts[0].endswith("python")
    if is_python and "-c" in parts[1:3]:
        return {"kind": "python_inline", "argv": parts,
                "reason": "内联 -c 命令，追加参数会破坏语义"}
    if is_python and "-m" in parts[1:3]:
        return {"kind": "python_module", "argv": parts,
                "reason": "python -m 模块入口，可追加参数"}
    if parts and parts[0] == "npm":
        return {"kind": "npm_run", "argv": parts, "reason": "npm 脚本入口，可追加参数"}
    # 契约里的入口可能带中文注解（如 `.../index.html（新指南；旧 ... 已退役）`），
    # 故按「含文档扩展名」判定，不要求字符串结尾匹配。
    low = ep.lower()
    if ".html" in low or ".htm" in low:
        return {"kind": "doc", "argv": [], "reason": "HTML 文档入口，需人工或浏览器打开"}
    if ".md" in low or ".txt" in low:
        return {"kind": "doc", "argv": [], "reason": "文本文档入口，非可执行命令"}
    return {"kind": "unknown", "argv": parts, "reason": f"无法识别的入口形态：{ep!r}"}


def portal_hint(repos_root: Path) -> dict | None:
    """allin 的门户入口在哪：优先源码态，其次 cordis-browser 内置快照。

    这是「入口收敛」的一环——allin 契约的 entrypoint 是 HTML 文档，
    对人的真实入口是门户 UI，不该让人自己去翻目录。
    """
    # 2026-12-09 门户从 allin 摘出并代码级整合进 cordis-browser：
    # 源码在 browser 仓的 apps/allin-portal/（cordis://portal/ 直供），
    # resources/console-ui/ 只是打包用构建产物。allin 侧的 console/apps/ui 已删除，
    # 不再作为候选——否则提示的是一条死路径。
    candidates = [
        ("source", repos_root / "cordis-browser" / "apps" / "allin-portal" / "index.html"),
        ("bundled", repos_root / "cordis-browser" / "resources" / "console-ui" / "index.html"),
    ]
    for kind, path in candidates:
        if path.is_file():
            return {"kind": kind, "path": path, "url": path.as_uri()}
    return None


def _dispatch_prefix(argv: list[str]) -> list[str]:
    """从 entrypoint argv 提取可追加参数的派发前缀。

    `python -m agent status`       → ['python','-m','agent']
    `npm run check`                → ['npm','run','check']  (npm 用 -- 传参，见下)
    其它形态原样返回（分类阶段已过滤不可转派者）。
    """
    if len(argv) >= 3 and argv[0].endswith("python") and "-m" in argv[1:3]:
        i = argv.index("-m")
        if i + 1 < len(argv):
            return argv[: i + 2]
    return list(argv)


def matrix(repos_root: Path) -> list[dict]:
    """五仓统一矩阵：role / entrypoint / 可转派性 / 转派命令示例。"""
    rows = []
    for row in load_contracts(repos_root):
        if not row["ok"]:
            rows.append({"repo": row["repo"], "ok": False,
                         "reason": row["reason"], "kind": "missing",
                         "dispatchable": False})
            continue
        c = row["contract"]
        cls = classify_entrypoint(c.get("entrypoint", ""))
        dispatchable = cls["kind"] in DISPATCHABLE
        item = {
            "repo": row["repo"], "ok": True,
            "role": c.get("role", "-"),
            "entrypoint": c.get("entrypoint", "-"),
            "verification": c.get("verification", "-"),
            "kind": cls["kind"], "dispatchable": dispatchable,
            "dispatch_reason": cls["reason"],
            "invoke": ("python -m agent entry --repo %s --run -- <args>" % row["repo"])
                      if dispatchable else "-",
        }
        if cls["kind"] == "doc":
            portal = portal_hint(repos_root)
            if portal:
                item["portal"] = portal
        rows.append(item)
    return rows


def dispatch(repo: str, extra_args: list[str], repos_root: Path, *,
             dry_run: bool = False, timeout: int = 1800) -> int:
    """把 extra_args 转给目标仓 entrypoint，退出码原样透传。

    * 不可转派的入口 → exit 3（前置不满足）+ 明说人工入口，不假装成功。
    * dry_run → 只打印将执行的 argv 与 cwd，exit 0。
    * 子进程异常 → exit 3，不吞成 0。
    """
    if repo not in MANAGED:
        print(f"[entry] 未知仓 {repo!r}；可选：{', '.join(MANAGED)}", file=sys.stderr)
        return 2
    row = next(r for r in load_contracts(repos_root) if r["repo"] == repo)
    if not row["ok"]:
        print(f"[entry] {repo} 契约不可用：{row['reason']}", file=sys.stderr)
        return 3
    c = row["contract"]
    cls = classify_entrypoint(c.get("entrypoint", ""))
    if cls["kind"] not in DISPATCHABLE:
        print(f"[entry] {repo} 的入口不可转派（{cls['kind']}）：{cls['reason']}",
              file=sys.stderr)
        ep = c.get("entrypoint", "")
        if cls["kind"] == "doc":
            print(f"[entry] 人工入口：{row['root'] / ep}", file=sys.stderr)
            print("[entry] 浏览器侧：cordis-browser 的 window.allin.openConsole() "
                  "或 resources/console-ui/index.html", file=sys.stderr)
        else:
            print(f"[entry] 人工执行：{ep}", file=sys.stderr)
        return 3
    # 两种派发语义，别混：
    # * 无额外参数 → 原样跑契约声明的入口（“打开这个仓的入口”）；
    # * 有额外参数 → **模块派发**：只取 `python -m <mod>` / `npm run <script>` 前缀，
    #   丢掉入口里的固定参数（如 `status` / `--help`），否则会拼出
    #   `python -m agent status ledger status` 这种垃圾命令（2026-12-09 实测踩到）。
    argv = list(cls["argv"]) + list(extra_args)
    if extra_args:
        argv = _dispatch_prefix(cls["argv"]) + list(extra_args)
    cwd = str(row["root"])
    if dry_run:
        print(f"[entry] cwd={cwd}")
        print(f"[entry] exec: {' '.join(argv)}")
        return 0
    try:
        proc = subprocess.run(argv, cwd=cwd, timeout=timeout)
    except FileNotFoundError:
        print(f"[entry] 可执行文件不存在：{argv[0]}", file=sys.stderr)
        return 3
    except subprocess.TimeoutExpired:
        print(f"[entry] 转派超时（{timeout}s）：{' '.join(argv)}", file=sys.stderr)
        return 3
    except (OSError, subprocess.SubprocessError) as exc:
        print(f"[entry] 转派失败：{exc}", file=sys.stderr)
        return 3
    return proc.returncode
