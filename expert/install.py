#!/usr/bin/env python3
"""把 four-repo-control 专家包装进本机 WorkBuddy，并登记到 experts 市场索引。

跨机用法（在 agent 仓根执行）：

    python expert/install.py            # 安装 + 登记
    python expert/install.py --check    # 只检查，不写入
    python expert/install.py --uninstall # 移走包并恢复索引登记

退出码：
    0  成功（或 --check 判定可安装）
    1  找不到 WorkBuddy 插件目录
    2  复制失败 / 字节校验不符
    3  索引登记失败
    4  需要人工处理（已存在且未加 --force）

纯标准库，不依赖 agent 仓的任何模块 —— 目标机即使 CLI 还没装好，也能先把包装上。
"""

import argparse
import hashlib
import io
import json
import os
import shutil
import sys
import time
from pathlib import Path

def find_pkg_dir():
    """定位包源目录：优先本脚本所在目录自身，其次同级任意含 plugin.json 的目录。

    不按固定名字找 —— 平台可能把包目录改成 `my-<name>` 等形式（他机实测），
    写死目录名会让脚本报「找不到包源」。
    """
    base = Path(__file__).resolve().parent
    if (base / ".codebuddy-plugin" / "plugin.json").is_file():
        return base
    for d in sorted(base.iterdir()):
        if d.is_dir() and (d / ".codebuddy-plugin" / "plugin.json").is_file():
            return d
    return None


SRC = find_pkg_dir()
PKG = ""
VERSION = ""
DESC = ""
if SRC is not None:
    try:
        _m = json.load(io.open(SRC / ".codebuddy-plugin" / "plugin.json", encoding="utf-8"))
        PKG = _m.get("name", "")
        VERSION = _m.get("version", "")
        DESC = _m.get("description", "")
    except Exception:  # noqa: BLE001
        PKG = ""


def err(code, msg):
    print("[install][FAIL] " + msg, file=sys.stderr)
    return code


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def wb_root():
    """本机 WorkBuddy 专家目录根：~/.workbuddy/plugins/marketplaces/my-experts。

    2026-12-08 修正：WorkBuddy 只检测 my-experts/plugins 下的专家包；
    旧值 experts/ 是 CodeBuddy 遗留路径，装进去字节全等也不会出现在专家中心。
    可用 WORKBUDDY_CONFIG_DIR 覆盖，与官方 register_expert.py 同口径。
    """
    cfg = os.environ.get("WORKBUDDY_CONFIG_DIR", "").strip()
    base = Path(cfg) if cfg else Path.home() / ".workbuddy"
    return base / "plugins" / "marketplaces" / "my-experts"



def check_src():
    """包源自检：只校验「装上去能不能用」，不校验首包的固定文件数。

    2026-12-09 修正：原来硬编码 5 目录 / 12 文件是 four-repo-control 的数字，
    用它卡同一内核派生的门面（如 ledger-keeper 只有 plugin.json + agents/）
    会把合规包判成不合规。改为校验平台的硬要求：
    * plugin.json 可解析且 name == plugin；
    * agents 数组里每个路径真实存在；
    * tags / quickPrompts 恰好 3 个（平台校验器硬要求）；
    * 声明了 avatar 才查文件。
    """
    if SRC is None or not SRC.is_dir():
        return err(2, "找不到包源目录：同级下没有任何含 .codebuddy-plugin/plugin.json 的目录")
    j = SRC / ".codebuddy-plugin" / "plugin.json"
    if not j.is_file():
        return err(2, "包源缺 .codebuddy-plugin/plugin.json：%s" % SRC)
    try:
        meta = json.load(io.open(j, encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return err(2, "plugin.json 无法解析：%s" % exc)
    # 只校验 name 非空且 == plugin —— 目录名不参与，平台可能改写（他机实测为 my- 前缀）
    if not meta.get("name") or meta.get("name") != meta.get("plugin"):
        return err(2, "plugin.json 的 name=%r / plugin=%r 不一致或为空"
                   % (meta.get("name"), meta.get("plugin")))
    for rel in meta.get("agents") or []:
        if not (SRC / rel).is_file():
            return err(2, "plugin.json 声明的 agents 路径不存在：%s" % rel)
    for key in ("tags", "quickPrompts"):
        n = len(meta.get(key) or [])
        if n != 3:
            return err(2, "plugin.json 的 %s 必须恰好 3 个（平台校验器要求），实际 %d" % (key, n))
    avatar = meta.get("avatar") or ""
    if avatar and not (SRC / avatar).is_file():
        return err(2, "plugin.json 声明了 avatar 但文件不存在：%s" % avatar)
    files = [p for p in SRC.rglob("*") if p.is_file()]
    dirs = [p for p in SRC.rglob("*") if p.is_dir()]
    print("[install] 源包自检通过：%d 目录 / %d 文件 / name=%s / version=%s"
          % (len(dirs), len(files), meta.get("name"), meta.get("version")))
    return 0


def register(idx, dry, dirname=None):
    """把四条登记进 marketplace.json（幂等）。返回 0 或错误码。"""
    entry = {
        "name": PKG,
        "source": "./plugins/" + (dirname or PKG),
        "version": VERSION,
        "description": "五仓总控对话入口：判任务类型选路，经 CLI 执行并按退出码报红绿，高风险动作逐项拦截，接线与月账一屏看清。",
    }
    if not idx.is_file():
        return err(3, "找不到市场索引：%s" % idx)
    data = json.load(io.open(idx, encoding="utf-8"))
    names = [x.get("name") for x in data.get("plugins", [])]
    if PKG in names:
        # 已登记时同步元信息：否则升了版本号 marketplace.json 还停在旧值，
        # 平台会按旧版本去找缓存目录，表象是「改了看不到」。
        changed = False
        for x in data.get("plugins", []):
            if x.get("name") != PKG:
                continue
            for k, v in (("version", VERSION), ("description", DESC), ("source", "./plugins/" + (dirname or PKG))):
                if v and x.get(k) != v:
                    x[k] = v
                    changed = True
        if changed and not dry:
            io.open(idx, "w", encoding="utf-8", newline="\n").write(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n")
            print("[install] 索引已更新 version/description（条目数 %d）" % len(names))
            return 0
        print("[install] 索引已登记且元信息一致，跳过（条目数 %d）" % len(names))
        return 0
    if dry:
        print("[install][check] 索引未登记，需要追加一条（现 %d 条）" % len(names))
        return 0
    bak = idx.with_suffix(".json.bak-%s" % time.strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(idx, bak)
    print("[install] 索引已备份 -> %s" % bak)
    data.setdefault("plugins", []).append(entry)
    with io.open(idx, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    again = json.load(io.open(idx, encoding="utf-8"))
    if not any(x.get("name") == PKG for x in again.get("plugins", [])):
        return err(3, "登记后复读不到条目")
    print("[install] 索引已登记（%d -> %d 条）" % (len(names), len(again["plugins"])))
    return 0


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("--check", action="store_true", help="只检查，不写入")
    ap.add_argument("--uninstall", action="store_true", help="移走包并回滚索引登记")
    ap.add_argument("--force", action="store_true", help="目标已存在时覆盖（旧版会先备份）")
    ap.add_argument("--package", default=None,
                    help="包源目录（默认：脚本所在目录）。用于装同一内核派生的其它门面，"
                         "如 expert/ledger-keeper")
    a = ap.parse_args()

    # 门面可复制性：包源可换，安装逻辑只有一份（不复制脚本、不特调）。
    if a.package:
        global SRC, PKG, VERSION, DESC
        SRC = Path(a.package).resolve()
        mm = {}
        pj = SRC / ".codebuddy-plugin" / "plugin.json"
        if pj.is_file():
            try:
                mm = json.load(io.open(pj, encoding="utf-8"))
            except Exception as exc:  # noqa: BLE001
                return err(2, "读不了 plugin.json：%s" % exc)
        PKG = mm.get("name", "")
        VERSION = mm.get("version", "")
        DESC = mm.get("description", "")

    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    rc = check_src()
    if rc:
        return rc

    root = wb_root()
    if not root.is_dir():
        return err(1, "找不到 WorkBuddy 插件目录：%s\n"
                      "      先确认本机装过 WorkBuddy 并至少打开过一次。" % root)

    plugins_dir = root / "plugins"
    target = plugins_dir / PKG
    # 平台可能把包目录改成 my-<name>（他机实测）；已存在就沿用那个名字，别另开一份
    alt = plugins_dir / ("my-" + PKG)
    if alt.is_dir() and not target.is_dir():
        target = alt
    dirname = target.name
    idx = root / ".codebuddy-plugin" / "marketplace.json"

    # 卸载
    if a.uninstall:
        if not target.exists():
            print("[install] 目标不存在，无需卸载：%s" % target)
        else:
            gone = target.with_name(PKG + ".removed-" + time.strftime("%Y%m%d-%H%M%S"))
            target.rename(gone)
            print("[install] 已移走 -> %s" % gone)
        if idx.is_file():
            data = json.load(io.open(idx, encoding="utf-8"))
            before = len(data.get("plugins", []))
            data["plugins"] = [x for x in data.get("plugins", []) if x.get("name") != PKG]
            if len(data["plugins"]) != before:
                with io.open(idx, "w", encoding="utf-8", newline="\n") as fh:
                    json.dump(data, fh, ensure_ascii=False, indent=2)
                    fh.write("\n")
                print("[install] 索引已回滚（%d -> %d 条）" % (before, len(data["plugins"])))
        print("[install] 重启 WorkBuddy 后生效。")
        return 0

    # 只检查
    if a.check:
        print("[install][check] 目标目录：%s" % target)
        print("[install][check] 已安装：%s" % ("是" if target.is_dir() else "否"))
        print("[install][check] 索引文件：%s" % ("有" if idx.is_file() else "缺"))
        if target.is_dir():
            same = sorted(p.relative_to(SRC).as_posix() for p in SRC.rglob("*") if p.is_file())
            diff = [r for r in same if not (target / r).is_file() or sha(target / r) != sha(SRC / r)]
            print("[install][check] 与源包一致：%s" % ("是" if not diff else "否：%s" % diff[:5]))
        return register(idx, dry=True, dirname=dirname) if idx.is_file() else err(3, "找不到索引：%s" % idx)

    # 安装
    if target.exists():
        if not a.force:
            return err(4, "目标已存在：%s\n      加 --force 覆盖（旧版会先备份到同级 .bak-<时间戳>）" % target)
        bak = target.with_name(PKG + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
        target.rename(bak)
        print("[install] 旧版已备份 -> %s" % bak)

    shutil.copytree(SRC, target)
    print("[install] 已复制 -> %s" % target)

    # 字节复核
    rels = [p.relative_to(SRC).as_posix() for p in SRC.rglob("*") if p.is_file()]
    bad = [r for r in rels if not (target / r).is_file() or sha(target / r) != sha(SRC / r)]
    if bad:
        return err(2, "复制后字节不符：%s" % bad)
    print("[install] 字节复核通过：%d 个文件全等" % len(rels))

    rc = register(idx, dry=False, dirname=dirname)
    if rc:
        return rc

    print("")
    print("[install] 完成。下一步：")
    dn = ""
    try:
        _pj = json.load(io.open(SRC / ".codebuddy-plugin" / "plugin.json", encoding="utf-8"))
        dn = ((_pj.get("displayName") or {}).get("zh") or "")
    except Exception:  # noqa: BLE001
        pass
    print("  1) 重启 WorkBuddy，专家列表里应出现「%s」" % (dn or PKG))
    print("  2) 目标机需能跑 `python -m agent --version`（否则一提问就会 boot:11 报红）")
    print("     五仓不在同一父目录时，先设 AGENT_REPOS_ROOT 指向五仓根")
    print("  3) 首次试问「查一下五仓接线」最省事：它同时验启动自证、wiring 14 边、@ 引用")
    return 0


if __name__ == "__main__":
    sys.exit(main())
