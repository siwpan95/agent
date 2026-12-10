#!/usr/bin/env python3
"""Package selfcheck: 9 sub-gates. green exit 0, red exit 1.

Gates
  1.1-1.9  plugin.json 字段与主体一致性
  2.1      文本预算（只含主卡 / references / plugin.json / README）
  2.2      结构口径：目录数 == 5、文件集合 == 蓝图登记表（多一少一都红）
  2.3      解释器副产物：__pycache__ 整目录按名豁免，但目录内只许 .pyc / .pyo
  3.1-3.4  路径与自引用扫描（绝对路径 / @ 引用 / 裸相对 / 写盘守卫）
  4.1-4.2  触发面词表 + 文案卫生（emoji / 色值 / 占位词）
  5.1-5.2  安装落点（P0-B3：README 必须有「安装落点」段且同段含「不进」）
  6.1      表覆盖（G1 / G3 各 20 行）
  7.1      能力反查（R5 / A2）：声明子命令集 ⊆ capabilities.yml 的 agent 组
  8.1-8.2  口径交叉校验：G4 白名单 ∩ G3 外发≠否 == 空；白名单声明数 == 实际条目数
  9.1      汇总与退出码

已知判据边界（写死，防夸大）
  - 3.4 是**模式级**静态扫描：能抓字面量与常见拼接，抓不到「运行时从数据里拼出的路径」。
    它只判「对路由台账的写盘调用」，不判脚本写其它文件。台账名比对**先把全部字面量拼成
    一条再转小写**，故大小写变体与拆字面量拼接同样命中（Windows 文件系统不区分大小写，
    这类写法真的会写进台账）；把台账号拆成「基名 + 后缀」两个**变量**再拼的写法仍漏
    （属常量折叠级，非本判据能力），本脚本自身不含台账文件名字面量，故不会自红。
  - 7.1 需要 <仓根>/agent/capabilities.yml 可达。不可达时**不得静默跳过**：判红并给补法；
    确需豁免用 `--skip-capability-crosscheck`，豁免会打印到输出里。
  - 8.1 / 8.2 是**解析型**判据：G4 编号行或 G3 外发列解析为空即判红，不静默放行。
"""
import json
import os
import re
import sys
from pathlib import Path

P = Path(__file__).resolve().parent.parent
# plugin.json 先加载：主卡文件名取 agentName 而非目录名 —— 目录名可能被平台改成
# `my-<name>` 等形式（他机实测），用目录名推文件名会当场假红。
J = json.loads((P / ".codebuddy-plugin" / "plugin.json").read_text(encoding="utf-8"))
BS = "/"
ABS = re.compile(r"[A-Za-z]:[\\/]|(?:^|[\s\"'(])(?:/Users|/home|/g/|~/)")
AT = re.compile(r"@(references|scripts|agents)/[A-Za-z0-9._-]+")
BARE = re.compile(r"(?:^|[^@\w/])\.?/?(?:references|scripts|agents)/[A-Za-z0-9._/-]+")
EMO = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
HEX = re.compile(r"#[0-9a-fA-F]{3,6}\b")
PH = "Lorem ipsum TODO TBD 待填".split()

# 触发面词表 = 蓝图 §5.1 的 18 词全集 + 原表保留的裸词「治理」（更严，不放松 P0-B1）
WORDS = ("allin 工作区治理 治理仓 仓库体检 门禁 文档索引 推送发版 建仓 repocheck "
         "repo_hygiene check:governance docs_index 治理门禁 巡检 盘位 敏感信息红线 "
         "冗余三查 记忆召回 治理").split()
WORDS_N = 18

SUBS = ("check entry verify audit wiring brief facts kb tool ai capabilities status "
        "doctor ledger hosts rollout flow task cdp guide").split()

REQ = ("name expertType version description author agents agentName displayName "
       "profession displayDescription avatar categoryId defaultInitPrompt plugin "
       "tags quickPrompts").split()

# 平台常量：行业分类 15 类枚举（判据快照 = standards §4，真比对而非形态比对）
CATS = set("""
01-ProductDesign 02-Engineering 03-GameSpatial 04-DataAI 05-MarketingGrowth
06-ContentCreative 07-SalesCommerce 08-FinanceInvestment 09-OperationsHR
10-ProjectQuality 11-SecurityCompliance 12-IndustryConsultant 13-TencentZone
14-WorldWise 15-Education
""".split())

# 预算表：只含被平台注入 / 被展示的文本。scripts/*.py 只在执行时被读，不占注入预算，故不设限。
CAP = ("README.md 4500 plugin.json 3200 %s.md 20000 g1-intent-routing.md 3000 "
       "g3-verdict-caliber.md 2000 g4-readonly-whitelist.md 900 g5-highrisk-runbook.md 2000 "
       "boundary-governance-skill.md 1200" % J["agentName"]).split()

# 结构口径：Team 型蓝图登记的 14 个文件（dirname 之外多一少一都红）
EXPECT = {
    ".codebuddy-plugin/plugin.json",
    "README.md",
    "agents/%s.md" % J["agentName"],
    "agents/ledger-keeper.md",
    "avatars/expert.png",
    "references/boundary-governance-skill.md",
    "references/g1-intent-routing.md",
    "references/g3-verdict-caliber.md",
    "references/g4-readonly-whitelist.md",
    "references/g5-highrisk-runbook.md",
    "scripts/boot.py",
    "scripts/gate_selfcheck.py",
    "scripts/highrisk_guard.py",
    "settings.json",
}
EXEMPT = ("__pycache__",)          # 解释器副产物豁免，不算结构与文件数
PYC = (".pyc", ".pyo")             # 豁免目录内只许这两种后缀
CAPS_REL = Path("agent") / "capabilities.yml"
GRP = re.compile(r"(?m)^\s{0,2}-\s*id\s*:\s*([A-Za-z0-9_-]+)\s*$")
CAPID = re.compile(r"(?m)^\s+-\s*\{\s*id\s*:\s*([A-Za-z0-9_-]+)\s*,")
ROW = re.compile(r"(?m)^\|\s*([a-z][a-z0-9-]*)\s*\|")

# 路由台账文件名用码位拼，避免本脚本自身出现该字面量（自指规避与绕过手法是同一枚硬币，
# 故改由「把所有字符串字面量拼成一条再小写」来判，拼接与大小写绕过同样命中）
LEDGER = "".join(map(chr, (114, 111, 117, 116, 101, 115, 46, 121, 97, 109, 108)))
LIT = re.compile(r'"([^"\\\n]*)"' + "|'([^'\\\n]*)'")
WRITE = re.compile(r"write_text|write_bytes|writelines|yaml\.\w*dump|\.write\s*\(|"
                   r"open\s*\([^)\n]*['\"][^'\"]*[wax+]|"
                   r"os\.replace|os\.rename|shutil\.copy|\.touch\s*\(", re.I)

# 门 8 用：G4 名单编号行 / G3 表格四列行 / 外发列的「非否」取值
WLIST = re.compile(r"(?m)^\d+\.\s+`([a-z][a-z0-9-]*)`")
ROW4 = re.compile(r"^`?([a-z][a-z0-9-]*)`?$")
EGRESS = ("是", "视参数")

RED = []
T = {p: p.read_text(encoding="utf-8", errors="replace") for p in sorted(P.rglob("*"))
     if p.is_file() and p.suffix in (".md", ".py", ".json")}
DOC = {p: t for p, t in T.items() if p.suffix != ".py"}


def chk(ok, tag, want="-", got=""):
    print("[%s] %s | want %s | got %s" % ("OK" if ok else "FAIL", tag, want, got or ok))
    ok or RED.append(tag)


def card():
    return T[P / "agents" / (J["agentName"] + ".md")]


def frontmatter():
    parts = card().split("---")
    return parts[1] if len(parts) > 2 else ""


def flat(src):
    """把源码里所有字符串字面量拼成一条，专治 "a"+"b" 拼接绕过。"""
    return "".join(a or b for a, b in LIT.findall(src))


def degraded():
    """降级模式声明：README 与主卡同时写明「降级」与「裸相对」。"""
    return all(all(w in t for w in ("降级", "裸相对"))
               for t in (T.get(P / "README.md", ""), card()))


# ---- 门 1：字段 ----
def g1():
    cjk = len(re.findall("[\u4e00-\u9fff]", J["displayDescription"]["zh"]))
    chk(not [k for k in REQ if k not in J], "1.1 req-16", "16 fields", len(J))
    # 目录名不参与判据：平台可能把包目录改成 my-<name> 等形式，name==plugin 才是平台的硬要求
    chk(J["name"] == J["plugin"], "1.2 name", "name == plugin", J["name"])
    chk(40 <= cjk <= 50, "1.3 cjk", "40-50", cjk)
    chk(len(J["tags"]) == 3 == len(J["quickPrompts"]), "1.4 tags", "3/3",
        "%d/%d" % (len(J["tags"]), len(J["quickPrompts"])))
    chk(J["defaultInitPrompt"] == J["quickPrompts"][0], "1.5 init", "byte equal")
    chk(J["categoryId"] in CATS, "1.6 cat", "15 类枚举真比对", J["categoryId"])
    chk(J["profession"] == J["displayName"], "1.7 prof", "equal")
    ags = J["agents"] if isinstance(J["agents"], list) else []
    miss = [a for a in ags if not (P / a).is_file()]
    chk(bool(ags) and not miss and len(ags) >= 1, "1.8 agents",
        ">=1 且路径存在", "%d listed / missing=%s" % (len(ags), miss))
    chk((P / J["avatar"]).is_file(), "1.9 avatar", "reachable", J["avatar"])


# ---- 门 2：预算 + 结构 ----
def g2():
    over = []
    for i in range(0, len(CAP), 2):
        f, cap = CAP[i], int(CAP[i + 1])
        n = next((p.stat().st_size for p in T if p.name == f), -1)
        print("   %d/%d %s" % (n, cap, f))
        if n < 0 or n > cap:
            over.append("%s=%d" % (f, n))
    chk(not over, "2.1 budget", "all<=cap", over)

    files = [p for p in P.rglob("*") if p.is_file()
             and not [x for x in p.parts if x in EXEMPT]]
    got = {p.relative_to(P).as_posix() for p in files}
    # 目录集合按真实目录枚举（含空目录），不从文件的父目录反推 ——
    # 后者看不见空目录：2026-12-08 实测往包内建空目录后本门仍 exit 0。
    dirs = sorted({p.relative_to(P).as_posix() for p in P.rglob("*")
                   if p.is_dir() and not [x for x in p.parts if x in EXEMPT]})
    extra, missing = sorted(got - EXPECT), sorted(EXPECT - got)
    chk(not extra and not missing and len(dirs) == 5, "2.2 structure",
        "5 dirs / %d files" % len(EXPECT),
        "dirs=%d files=%d extra=%s missing=%s" % (len(dirs), len(got), extra, missing))

    # 2.3 豁免目录收窄：目录名仍豁免，但目录内出现非 .pyc / .pyo 的内容即红
    junk = [p.relative_to(P).as_posix() for p in P.rglob("*")
            if p.is_file() and [x for x in p.relative_to(P).parts if x in EXEMPT]
            and p.suffix.lower() not in PYC]
    chk(not junk, "2.3 pycache", "0 非 .pyc/.pyo", junk)


# ---- 门 3：路径与自引用 ----
def g3():
    s1 = [p.name + ":" + m.group() for p, t in T.items() for m in ABS.finditer(t)]
    refs = [m.group() for t in DOC.values() for m in AT.finditer(t)]
    brk = [r for r in refs if "#" in r or not (P / r[1:]).is_file()]
    raw = [m.group().strip() for p, t in DOC.items() if p.suffix == ".md"
           for m in BARE.finditer(t)]
    up = [p.name for p, t in T.items() if ".." + BS in t]
    deg = degraded()
    chk(not s1, "3.1 S1", "0 hit", s1[:2])

    if refs:
        chk(not brk, "3.2 S2/5", "@>0 且 0 broken", "%d refs / %d broken" % (len(refs), len(brk)))
    else:
        chk(deg, "3.2 S2/5", "@==0 -> 需降级声明", "degrade_declared=%s" % deg)

    if refs:
        chk(not raw and not up, "3.3 S3/4", "0 bare / 0 up",
            "%d bare / %d up" % (len(raw), len(up)))
    else:
        rel = [re.sub(r"^\W+", "", x) for x in raw]
        bk = [x for x in rel if not (P / x).is_file()]
        chk(deg and bool(raw) and not bk and not up, "3.3 S3/4",
            "降级模式：bare>0 且 0 broken / 0 up",
            "%d bare / %d broken / %d up" % (len(rel), len(bk), len(up)))

    wr = [p.name for p, t in T.items()
          if p.suffix == ".py" and LEDGER in flat(t).lower() and WRITE.search(t)]
    chk(not wr, "3.4 B2", "0 script", wr)


# ---- 门 4：触发面 + 文案 ----
def g4():
    scope = json.dumps(J, ensure_ascii=False) + "\n" + frontmatter()
    hit = [w for w in WORDS if w in scope]
    chk(len(WORDS) >= WORDS_N and not hit, "4.1 words",
        "0 hit / %d 词（蓝图 18+1）" % len(WORDS), hit[:3])
    dirty = [p.name for p, t in DOC.items()
             if EMO.search(t) or HEX.search(t) or any(w in t for w in PH)]
    chk(not dirty, "4.2 copy", "0 file", dirty)


# ---- 门 5：落点 ----
def g5():
    q = [x.lower() for x in P.parts]
    tok = ".workbuddy" + BS + "skills"
    bad = [p.name for p, t in DOC.items()
           if any(tok in L and "禁止" not in L and "不进" not in L for L in t.splitlines())]
    chk(not any(q[i] == ".workbuddy" and q[i + 1] == "skills" for i in range(len(q) - 1)),
        "5.1 loc", "not skills dir", P.name)

    rd = T.get(P / "README.md", "")
    m = re.search(r"(?m)^#+\s*安装落点\s*$", rd)
    sec = ""
    if m:
        rest = rd[m.end():]
        nxt = re.search(r"(?m)^#+\s", rest)
        sec = rest[:nxt.start()] if nxt else rest
    pos = bool(m) and tok in sec and any(w in sec for w in ("不进", "禁止"))
    chk(pos and not bad, "5.2 B3", "README 安装落点段含「不进 %s」" % tok,
        "has_section=%s neg_ok=%s" % (bool(m), not bad))


# ---- 门 6：表覆盖 ----
def g6():
    def cov(n):
        t = (P / "references" / n).read_text(encoding="utf-8")
        return [s for s in SUBS if re.search(r"(?m)^\|\s*`?" + s + r"`?\s*\|", t)]
    a, b = cov("g1-intent-routing.md"), cov("g3-verdict-caliber.md")
    chk(len(a) == 20 == len(b), "6.1 cover", "20/20", "%d/%d" % (len(a), len(b)))


# ---- 门 7：能力反查（R5 / A2）----
def caps_file():
    cands = []
    env = os.environ.get("AGENT_REPOS_ROOT", "").strip()
    if env:
        cands.append(Path(env))
    here = Path.cwd()
    cands.extend([here] + list(here.parents))
    for d in cands:
        if (d / CAPS_REL).is_file():
            return d / CAPS_REL
        if d.name == "agent" and (d / "capabilities.yml").is_file():
            return d / "capabilities.yml"
    return None


def parse_groups(text):
    """无第三方 YAML 库：该文件是 `- { id: x, args: [...] }` 单行 flow map，正则足够。"""
    groups, cur = {}, None
    for line in text.splitlines():
        m = GRP.match(line)
        if m:
            cur = m.group(1)
            groups[cur] = []
            continue
        m = CAPID.match(line)
        if m and cur:
            groups[cur].append(m.group(1))
    return groups


def g7(skip):
    if skip:
        print("[SKIP] 7.1 xcheck | --skip-capability-crosscheck：能力反查未验证（豁免已显式声明）")
        return
    cf = caps_file()
    if cf is None:
        chk(False, "7.1 xcheck", "capabilities.yml 可达",
            "不可达：需 AGENT_REPOS_ROOT 指向四仓根，或在四仓树内运行")
        return
    ids = parse_groups(cf.read_text(encoding="utf-8", errors="replace")).get("agent", [])
    declared = sorted(set(ROW.findall(T[P / "references" / "g1-intent-routing.md"])))
    print("   caps=%s agent=%d" % (cf, len(ids)))
    miss_g1 = sorted(set(declared) - set(ids))
    miss_sub = sorted(set(SUBS) - set(ids))
    chk(bool(ids) and not miss_g1 and not miss_sub, "7.1 xcheck",
        "G1(%d)⊆agent(%d) 且 SUBS(%d)⊆agent" % (len(declared), len(ids), len(SUBS)),
        "missing_g1=%s missing_subs=%s" % (miss_g1, miss_sub))


# ---- 门 8：口径交叉校验（防「既在可直接跑白名单、又被标为外发」的自相矛盾）----
def whitelist():
    """G4 名单：只认「N. `cmd`」编号行；解析为空由 8.1 判红，不静默放行。"""
    return WLIST.findall(T[P / "references" / "g4-readonly-whitelist.md"])


def egress_set():
    """G3 表「外发」列不是「否」的子命令集（是 / 视参数都算外发可能）。

    解析不成 4 格的行必须报出来：曾在某一格里塞一个竖线就让整行被静默丢弃，
    该子命令随之从外发集合消失、8.1 交集仍为空（2026-12-08 审计实测的假绿通道）。
    """
    cells_by_cmd, dropped = {}, []
    for line in T[P / "references" / "g3-verdict-caliber.md"].splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cells or not ROW4.match(cells[0]):
            continue
        if len(cells) != 4:
            dropped.append("%s=%d格" % (cells[0], len(cells)))
            continue
        cells_by_cmd[cells[0].strip("`")] = cells[3]
    return sorted(k for k, v in cells_by_cmd.items() if v.startswith(EGRESS)), dropped, len(cells_by_cmd)


def g8():
    wl = whitelist()
    eg, dropped, parsed = egress_set()
    dup = sorted(set(wl) & set(eg))
    chk(bool(wl) and bool(eg) and not dup, "8.1 disjoint",
        "G4(%d) ∩ 外发≠否(%d) == 空" % (len(wl), len(eg)),
        "白名单=%s 外发=%s 交集=%s" % (wl, eg, dup))

    chk(not dropped and parsed == len(SUBS), "8.3 rows",
        "G3 %d 行均解析为 4 格" % len(SUBS),
        "parsed=%d dropped=%s" % (parsed, dropped))

    head = re.search(r"可直接跑（(\d+) 项", T[P / "references" / "g4-readonly-whitelist.md"])
    card_n = re.findall(r"(?:G4 白名单[，里的]*\s*|可直接跑的\s*)(\d+)\s*[项个]", card())
    ok = bool(head) and int(head.group(1)) == len(wl) and bool(card_n) \
        and all(int(x) == len(wl) for x in card_n)
    chk(ok, "8.2 wl-count", "G4 表头与主卡声明数 == 实际条目数",
        "g4表头=%s 主卡=%s 实际=%d" % (head.group(1) if head else None, card_n, len(wl)))


def main(argv):
    skip = "--skip-capability-crosscheck" in argv
    for fn in (g1, g2, g3, g4, g5, g6):
        fn()
    g7(skip)
    g8()
    chk(not RED, "9.1 sum", "exit 0, all green", RED)
    return 0 if not RED else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
