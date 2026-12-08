#!/usr/bin/env python3
"""G5: plan -> confirm each item -> IN_SYNC. Read-only on repos.

kinds: push/create/delete/secret/structure. exit 0 ok / 1 red / 2 usage / 3 precondition.
"""
import os
import re
import subprocess
import sys
from pathlib import Path

ENV = "AGENT_REPOS_ROOT"
NAMES = ("agent", "allin", "allin-governance", "govrule", "allin-PKM")
SECRET = re.compile(r"(?i)(-----BEGIN|api[_-]?key|passwd|password|secret|token)[\s:=]")
STRUCT = re.compile(r"(?i)(^|/)(config|settings|orchestration|wiring|schema)(/|$)")
USAGE = "usage: plan|check|postcheck REPO [CONFIRM|REMOTE]"


def git(repo, *args):
  try:
    r = subprocess.run(["git", "-C", str(repo), *args],
                       capture_output=True, text=True, timeout=120)
  except (OSError, subprocess.SubprocessError):
    return 3, ""
  return r.returncode, r.stdout.strip()


def bad(code, msg):
  print("[FAIL] " + msg, file=sys.stderr)
  return code


def root():
  env = os.environ.get(ENV, "").strip()
  if env and (Path(env) / "agent").is_dir():
    return Path(env)
  rc, top = git(Path.cwd(), "rev-parse", "--show-toplevel")
  if rc or not top:
    return None
  t = Path(top)
  return t.parent if t.name in NAMES else t


def repo_of(name):
  """仓名必须先过 NAMES 白名单：仓外绝对路径 / 上跳 / 任意目录一律不解析，
  否则 plan 可被用来枚举仓外任意 git 仓的变更文件名（只读元数据级泄露）。"""
  if name not in NAMES:
    return None
  base = root()
  if base is None:
    return None
  p = base / name
  return p if p.is_dir() else None


def kind(line):
  c, p = line[:2], line[3:].strip()
  if "D" in c:
    return "delete"
  if "?" in c or "A" in c:
    return "create"
  if SECRET.search(p):
    return "secret"
  return "structure" if STRUCT.search(p) else "push"


def plan(repo, rows):
  stat = git(repo, "diff", "--stat")[1]
  print("REPO=%s\nSCOPE_COUNT=%d" % (repo, len(rows)))
  print("\n".join("%d\t%s\t%s" % (i, kind(l), l.strip())
                  for i, l in enumerate(rows, 1)))
  print("DIFF_STAT:", stat or "-")
  print("[WAIT] confirm each index separately")
  return 0


def check(rows, raw):
  toks = [t for t in re.split(r"[,\s]+", raw.strip()) if t]
  if not toks or not all(t.isdigit() for t in toks):
    return bad(1, "indexes only: %r" % raw)
  got, want = {int(t) for t in toks}, set(range(1, len(rows) + 1))
  if got != want:
    return bad(1, "mismatch: missing %s extra %s"
               % (sorted(want - got), sorted(got - want)))
  print("[OK] confirm passed: %d of %d" % (len(got), len(rows)))
  return 0


def post(repo, remote):
  rc, branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
  if rc:
    return bad(3, "no branch")
  local = git(repo, "rev-parse", "HEAD")[1]
  if not local:
    return bad(3, "no local HEAD")
  rc, out = git(repo, "ls-remote", remote, "refs/heads/" + branch)
  if rc or not out:
    return bad(1, "no remote ref: %s/%s" % (remote, branch))
  head = out.split()[0]
  ok = head == local
  print("BRANCH=%s\nLOCAL=%s\nREMOTE=%s" % (branch, local, head))
  print("[%s] %s" % ("OK" if ok else "FAIL", "IN_SYNC" if ok else "DRIFT"))
  return 0 if ok else 1


def main(argv):
  if len(argv) < 2 or argv[0] not in ("plan", "check", "postcheck"):
    return bad(2, USAGE)
  repo = repo_of(argv[1])
  if repo is None:
    return bad(3, "repo unresolved: %s | legal: %s"
               % (argv[1], " ".join(NAMES)))
  arg = argv[2] if len(argv) > 2 else ""
  if argv[0] == "postcheck":
    return post(repo, arg or "origin")
  rc, out = git(repo, "status", "--short")
  if rc:
    return bad(3, "git status failed")
  rows = [x for x in out.splitlines() if x.strip()]
  return plan(repo, rows) if argv[0] == "plan" else check(rows, arg)


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
