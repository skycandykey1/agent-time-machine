#!/usr/bin/env python3
"""Self-check: snap → keep editing → restore must make the worktree match the
snapshot EXACTLY, including deleting files created after it and resurrecting
deleted files. Run: python test_timemachine.py"""
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def run_atm(cwd, *args):
    r = subprocess.run([sys.executable, os.path.join(HERE, "timemachine.py"), *args],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", cwd=cwd)
    assert r.returncode == 0, f"atm {args} failed:\n{r.stdout}\n{r.stderr}"
    return r.stdout


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True,
                   capture_output=True, text=True)


def write(cwd, name, content):
    with open(os.path.join(cwd, name), "w", encoding="utf-8") as f:
        f.write(content)


def read(cwd, name):
    p = os.path.join(cwd, name)
    return open(p, encoding="utf-8").read() if os.path.exists(p) else None


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    with tempfile.TemporaryDirectory() as d:
        git(d, "init", "-q")
        git(d, "config", "user.email", "t@t")
        git(d, "config", "user.name", "t")
        write(d, "a.txt", "v1")
        git(d, "add", "-A")
        git(d, "commit", "-qm", "init")

        # baseline state: a=v2, b=new (b untracked)
        write(d, "a.txt", "v2")
        write(d, "b.txt", "new")
        run_atm(d, "snap", "baseline")

        # keep editing: a=v3, delete b, add c
        write(d, "a.txt", "v3")
        os.remove(os.path.join(d, "b.txt"))
        write(d, "c.txt", "c")

        # diff must report the changes
        out = run_atm(d, "diff", "baseline")
        assert "a.txt" in out and "b.txt" in out and "c.txt" in out, f"diff missing files:\n{out}"

        run_atm(d, "undo")  # go back to the 'baseline' snapshot

        assert read(d, "a.txt") == "v2", f"a wrong: {read(d, 'a.txt')!r}"          # re-edited
        assert read(d, "b.txt") == "new", f"b not resurrected: {read(d, 'b.txt')!r}"  # resurrected
        assert read(d, "c.txt") is None, "c (created after) not deleted"           # new file removed

        # restore must itself be undoable: the auto snapshot was created
        out = run_atm(d, "list")
        assert "auto before restore" in out, f"missing auto-snapshot:\n{out}"

    print("OK — all asserts pass.")


if __name__ == "__main__":
    main()
