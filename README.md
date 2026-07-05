# Agent Time Machine

**One-command undo for AI agent file edits, in any git repo.** A single Python file, pure stdlib, a thin wrapper around `git` plumbing.

Works with Claude Code, Cursor, Copilot, Aider — anything that edits files on your disk.

```
$ python timemachine.py snap "before letting the AI refactor"
✓ Snapped [20260705-201501] before letting the AI refactor  (a1b2c3d4e5)

  ... the agent goes wild: edits 12 files, deletes one, creates three ...

$ python timemachine.py undo
✓ Restored [20260705-201501] before letting the AI refactor. Deleted 3 file(s) created after it.
```

## Why not just use git?

Git *is* a time machine. This tool only removes the three points of friction that make it awkward mid-agent-session:

1. **Snapshots include untracked files** (agents love creating new files) — and never touch your HEAD, index, staged changes, or branch state. You can snap in the middle of anything.
2. **Rollback is one command** — including deleting files the agent created after the snapshot and resurrecting files the agent deleted. `git stash` / `git checkout` don't do all three.
3. **Restore always auto-snapshots first** — every undo is itself undoable. You can never lose work by restoring.

## How it works

A snapshot is a real git commit object holding the entire worktree (tracked + untracked, respecting `.gitignore`), built with `git commit-tree` through a **temporary index** — so your real index and HEAD are never touched. Snapshots live in your repo's object store; the timeline lives in `.agent-timemachine/log.jsonl` (self-ignoring, never included in snapshots).

No daemon, no watcher, no dependencies. If you delete the tool, your repo is exactly as git left it.

## Install

Drop `timemachine.py` anywhere (it operates on whatever repo you run it in):

```bash
curl -O https://raw.githubusercontent.com/skycandykey1/agent-time-machine/main/timemachine.py
```

## Usage

```bash
python timemachine.py snap [label]     # capture current state
python timemachine.py list             # print the timeline
python timemachine.py diff <id|label>  # preview what restore would change
python timemachine.py restore <id|label>  # make worktree match a snapshot exactly
python timemachine.py undo             # one step back (most recent snapshot)
```

## Auto-snap before every AI edit (Claude Code)

Add to `.claude/settings.json` — a snapshot is taken before every `Edit`/`Write`, so `undo` always has a restore point:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Edit|Write|MultiEdit",
        "hooks": [
          { "type": "command", "command": "python path/to/timemachine.py snap auto-AI" }
        ]
      }
    ]
  }
}
```

## Guarantees

- Never touches HEAD, the real index, staged changes, or branch state.
- Restore makes the worktree match the snapshot **exactly**: re-edits changed files, deletes files created after the snapshot, resurrects files deleted after it.
- Every restore auto-snapshots first — nothing is ever lost.
- Respects `.gitignore` (snapshots won't swallow `node_modules/`).

## Test

```bash
python test_timemachine.py   # OK — all asserts pass.
```

## License

MIT
