#!/usr/bin/env python3
"""Agent Time Machine — undo AI agent file edits in any git repo.

A snapshot is a commit object holding the ENTIRE worktree (tracked + untracked
files, minus .gitignore) created via `git commit-tree` with a temp index, so it
NEVER touches your HEAD/index/working state. Restore always auto-snapshots
first, so you can never lose work.

Commands:
  snap [label]    capture the current state
  list            print the timeline
  diff <id>       preview what restore <id> would change
  restore <id>    make the worktree match a snapshot exactly (auto-snaps first)
  undo            restore the most recent snapshot in the log (= "one step back")

Auto-snap before every AI edit (optional) — add to .claude/settings.json:
  "hooks": { "PreToolUse": [ { "matcher": "Edit|Write|MultiEdit",
    "hooks": [ { "type": "command",
      "command": "python timemachine.py snap auto-AI" } ] } ] }
"""
import json
import os
import subprocess
import sys
import tempfile
import time

LOG_REL = ".agent-timemachine/log.jsonl"
# identity used when git has no configured user, so commit-tree never dies
_ENV = {**os.environ, "GIT_AUTHOR_NAME": "agent-time-machine",
        "GIT_AUTHOR_EMAIL": "atm@local", "GIT_COMMITTER_NAME": "agent-time-machine",
        "GIT_COMMITTER_EMAIL": "atm@local"}


def git(*args, env=None, check=True):
    r = subprocess.run(["git", *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env or _ENV)
    if check and r.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed:\n{r.stderr.strip()}")
    return r.stdout.strip()


def repo_root():
    r = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise SystemExit("Not a git repo — Agent Time Machine needs git.")
    return r.stdout.strip()


def _snapshot_commit(root, label):
    """Create a commit holding the full current worktree, return its SHA.
    No log entry, never touches the real index."""
    fd, idx = tempfile.mkstemp(prefix="atm-idx-")
    os.close(fd)
    os.remove(idx)  # git wants a clean (non-existent) index file
    env = {**_ENV, "GIT_INDEX_FILE": idx}
    try:
        git("add", "-A", env=env)               # stage untracked files too (respects .gitignore)
        tree = git("write-tree", env=env)
        head = subprocess.run(["git", "rev-parse", "-q", "--verify", "HEAD"],
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace").stdout.strip()
        parent = ["-p", head] if head else []
        return git("commit-tree", tree, *parent, "-m", f"atm: {label}", env=env)
    finally:
        if os.path.exists(idx):
            os.remove(idx)


def _log_path(root):
    p = os.path.join(root, LOG_REL)
    d = os.path.dirname(p)
    os.makedirs(d, exist_ok=True)
    gi = os.path.join(d, ".gitignore")  # self-ignore: snapshots never include the tool's own log
    if not os.path.exists(gi):
        with open(gi, "w", encoding="utf-8") as f:
            f.write("*\n")
    return p


def _read_log(root):
    p = os.path.join(root, LOG_REL)
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def cmd_snap(root, label):
    label = label or "snapshot"
    commit = _snapshot_commit(root, label)
    sid = time.strftime("%Y%m%d-%H%M%S")
    entry = {"id": sid, "commit": commit, "time": time.strftime("%Y-%m-%d %H:%M:%S"),
             "label": label}
    with open(_log_path(root), "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"✓ Snapped [{sid}] {label}  ({commit[:10]})")
    return entry


def cmd_list(root):
    log = _read_log(root)
    if not log:
        print("No snapshots yet. Run: timemachine.py snap [label]")
        return
    print("Timeline (newest at the bottom):")
    for e in log:
        print(f"  {e['id']}  {e['time']}  {e['commit'][:10]}  — {e['label']}")


def _find(root, sid):
    if not sid:
        raise SystemExit("Need a snapshot id/label. See: timemachine.py list")
    # match by id, commit prefix, or label (duplicate labels → newest wins)
    matches = [e for e in _read_log(root)
               if e["id"] == sid or e["commit"].startswith(sid) or e["label"] == sid]
    if matches:
        return matches[-1]
    raise SystemExit(f"Snapshot '{sid}' not found. See: timemachine.py list")


def cmd_diff(root, sid):
    e = _find(root, sid)
    cur = _snapshot_commit(root, "now")  # temp snapshot so untracked files are compared too
    out = git("diff", "--stat", e["commit"], cur)
    print(f"Restoring [{e['id']}] {e['label']} would change:")
    print(out if out else "  (nothing — worktree already matches)")


def cmd_restore(root, sid):
    e = _find(root, sid)
    target = e["commit"]
    safety = cmd_snap(root, f"auto before restore {e['id']}")  # always snap first → every restore is undoable
    cur = safety["commit"]
    # files created AFTER the target snapshot (in cur, not in target) → delete from worktree
    added = git("diff", "--name-only", "--diff-filter=A", target, cur)
    removed = [f for f in added.splitlines() if f]
    for f in removed:
        fp = os.path.join(root, f)
        if os.path.exists(fp):
            os.remove(fp)
    # write every file of the target out to the worktree (re-edit + resurrect deleted files),
    # never touching the real index
    fd, idx = tempfile.mkstemp(prefix="atm-idx-")
    os.close(fd)
    os.remove(idx)
    env = {**_ENV, "GIT_INDEX_FILE": idx}
    try:
        git("read-tree", target, env=env)
        subprocess.run(["git", "checkout-index", "-a", "-f"], env=env, cwd=root,
                       capture_output=True, text=True)
    finally:
        if os.path.exists(idx):
            os.remove(idx)
    print(f"✓ Restored [{e['id']}] {e['label']}. "
          f"Deleted {len(removed)} file(s) created after it. (Undo this: restore {safety['id']})")


def cmd_undo(root):
    log = _read_log(root)
    snaps = [e for e in log if not e["label"].startswith("auto before restore")]
    if not snaps:
        raise SystemExit("No snapshot to go back to. Run snap first.")
    cmd_restore(root, snaps[-1]["id"])


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # Windows console defaults to cp1252
    except Exception:
        pass
    if not argv:
        print(__doc__)
        return
    root = repo_root()
    cmd, rest = argv[0], argv[1:]
    if cmd == "snap":
        cmd_snap(root, " ".join(rest))
    elif cmd == "list":
        cmd_list(root)
    elif cmd == "diff":
        cmd_diff(root, rest[0] if rest else "")
    elif cmd == "restore":
        if not rest:
            raise SystemExit("Need an id: timemachine.py restore <id>")
        cmd_restore(root, rest[0])
    elif cmd == "undo":
        cmd_undo(root)
    else:
        raise SystemExit(f"Unknown command '{cmd}'. See: timemachine.py")


if __name__ == "__main__":
    main(sys.argv[1:])
