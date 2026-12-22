#!/usr/bin/env python3
"""Install the plan, build, review setup for Claude Code.

    setup_agents.py plan      --scope user            show the exact diff, change nothing (the default)
    setup_agents.py install   --scope user            make those changes
    setup_agents.py status    --scope user            show what is installed
    setup_agents.py uninstall --scope user            take it out again (add --dry-run to look first)

Use --scope project --project DIR for one project instead of every project.

It writes three agent files, one marked block in CLAUDE.md, and a small record
folder with backups. It never writes to a settings file.
Standard library only.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

NAME = "snoozey-plan-build-review"
ASSETS = Path(__file__).resolve().parent.parent / "assets"
AGENTS = ("snoozey-builder", "snoozey-reader", "snoozey-reviewer")
START = "<!-- %s:start -->" % NAME
END = "<!-- %s:end -->" % NAME
START_LINE = re.compile(rb"^" + re.escape(START.encode()) + rb"[ \t]*\r?$", re.M)
END_LINE = re.compile(rb"^" + re.escape(END.encode()) + rb"[ \t]*(?:\r?\n|\r?\Z)", re.M)
BACKUP_NAME = re.compile(r"^\d{8}-\d{6}-\d{2}-.+\.bak$")


class Stop(Exception):
    """A reason to change nothing."""


class UndoFailed(Exception):
    """A step failed, and some earlier steps could not be put back."""

    def __init__(self, error, left):
        super().__init__(error)
        self.error, self.left = error, left


# ---------- small helpers ----------

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read(path: Path):
    """The file's bytes, or None when nothing is there."""
    if path.is_file():
        return path.read_bytes()
    if os.path.lexists(str(path)):
        kind = "a link to a missing file" if path.is_symlink() else "not a normal file"
        raise Stop("%s is %s. Fix that first. Nothing was changed." % (path, kind))
    return None


def is_inside(path: Path, folder: Path) -> bool:
    path, folder = path.resolve(), folder.resolve()
    return path == folder or folder in path.parents


def write_file(path: Path, data: bytes) -> None:
    """Swap the file in one step, so a crash never leaves half a file."""
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix="." + NAME + "-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        if path.exists():
            shutil.copymode(str(path), tmp)
        else:
            mask = os.umask(0)
            os.umask(mask)
            os.chmod(tmp, 0o666 & ~mask)
        os.replace(tmp, str(path))
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


# ---------- where things go ----------

class Target:
    """The folders for one scope."""

    def __init__(self, scope: str, project=None):
        self.scope = scope
        raw = os.environ.get("CLAUDE_CONFIG_DIR")
        if raw and not Path(raw).is_absolute():
            raise Stop("CLAUDE_CONFIG_DIR must be a full path. It is set to: %s" % raw)
        self.config = Path(raw) if raw else Path.home() / ".claude"
        self.project = None
        if scope == "user":
            self.base = self.config
        else:
            self.project = Path(project or os.getcwd()).resolve()
            if not self.project.is_dir():
                raise Stop("No such project folder: %s" % self.project)
            self.base = self.project / ".claude"
            personal = {self.config.resolve(), (Path.home() / ".claude").resolve()}
            if self.base.resolve() in personal:
                raise Stop("That folder holds your personal Claude Code files. Use --scope user, "
                           "or give the path of a real project.")
        self.agents = self.base / "agents"
        self.state = self.base / NAME
        self.record_file = self.state / "record.json"
        for folder in (self.base, self.agents, self.state, self.state / "backups"):
            if os.path.lexists(str(folder)) and not folder.is_dir():
                raise Stop("%s is not a folder. Nothing was changed." % folder)
            self.keep_inside(folder)

    def keep_inside(self, path: Path) -> None:
        """A project may not send writes somewhere else through a link."""
        if self.project and not is_inside(path, self.project):
            raise Stop("%s is a link that leaves the project (to %s). Nothing was changed."
                       % (path, path.resolve()))

    def agent(self, name: str) -> Path:
        return self.agents / (name + ".md")

    def record(self):
        data = read(self.record_file)
        if data is None:
            return None
        try:
            record = json.loads(data.decode("utf-8"))
            if (not isinstance(record["agents"], dict) or record["reviewer_model"] not in ("opus", "sonnet")
                    or not isinstance(record["claude_md"], (dict, type(None)))
                    or not isinstance(record["created_dirs"], list)):
                raise ValueError
            block = record["claude_md"]
            if block and (block["gap"] not in ("", "\n", "\r\n", "\n\n", "\r\n\r\n")
                          or not {"path", "created", "block", "original"} <= set(block)):
                raise ValueError
        except (ValueError, KeyError, TypeError, UnicodeDecodeError):
            raise Stop("The install record is damaged: %s. Nothing was changed." % self.record_file)
        return record

    def claude_md(self, record) -> Path:
        """The CLAUDE.md to use. Prefers the one already used, then one that exists."""
        if self.scope == "user":
            return self.config / "CLAUDE.md"
        choices = {"CLAUDE.md": self.project / "CLAUDE.md",
                   ".claude/CLAUDE.md": self.base / "CLAUDE.md"}
        used = ((record or {}).get("claude_md") or {}).get("path")
        if used in choices:
            return choices[used]
        there = [path for path in choices.values() if os.path.lexists(str(path))]
        for path in there:
            if path.is_file() and START_LINE.search(path.read_bytes()):
                return path
        return there[0] if there else choices["CLAUDE.md"]

    def claude_md_key(self, path: Path) -> str:
        return ".claude/CLAUDE.md" if self.project and path.parent == self.base else "CLAUDE.md"

    def agents_md_in_use(self):
        """An AGENTS.md that Claude Code would stop reading if we added a CLAUDE.md."""
        found = None
        home = Path.home().resolve()
        for folder in [self.project] + list(self.project.parents):
            if folder == folder.parent:
                break
            names = ["CLAUDE.md", "CLAUDE.local.md"]
            if folder != home:
                names.append(".claude/CLAUDE.md")
            if any((folder / name).is_file() for name in names):
                return None
            for name in ("AGENTS.md", ".claude/AGENTS.md"):
                if found is None and (folder / name).is_file():
                    found = folder / name
        return found


# ---------- the marked block ----------

def find_block(data: bytes, path: Path):
    """(start, end) of our block, or None. Stops if the markers are broken."""
    starts, ends = list(START_LINE.finditer(data)), list(END_LINE.finditer(data))
    if not starts and not ends:
        return None
    if len(starts) != 1 or len(ends) != 1 or starts[0].start() > ends[0].start():
        raise Stop("The markers in %s are broken or appear twice. Fix them by hand: keep one start "
                   "line and one end line. Nothing was changed." % path)
    return starts[0].start(), ends[0].end()


def block_sha(data: bytes) -> str:
    """Ignores line-ending style and the final newline."""
    return sha(data.replace(b"\r\n", b"\n").rstrip(b"\n"))


def add_block(before: bytes, block: bytes):
    """The new file, and the exact bytes put between the old text and the block."""
    newline = b"\r\n" if b"\r\n" in before else b"\n"
    block = block.replace(b"\n", newline)
    if not before:
        gap = b""
    elif before.endswith(b"\n"):
        gap = newline
    else:
        gap = newline * 2
    return before + gap + block, gap


def remove_block(data: bytes, span, gap: bytes) -> bytes:
    head, tail = data[:span[0]], data[span[1]:]
    if gap and head.endswith(gap):
        head = head[:-len(gap)]
    if tail and head and not head.endswith(b"\n"):
        head += b"\r\n" if b"\r\n" in data else b"\n"
    return head + tail


def shipped_agent(name: str, reviewer_model: str) -> bytes:
    data = (ASSETS / "agents" / (name + ".md")).read_bytes().replace(b"\r\n", b"\n")
    if name == "snoozey-reviewer" and reviewer_model != "opus":
        data = data.replace(b"\nmodel: opus\n", b"\nmodel: " + reviewer_model.encode() + b"\n", 1)
    return data


def shipped_block() -> bytes:
    return (ASSETS / "claude-md-block.md").read_bytes().replace(b"\r\n", b"\n")


# ---------- a set of changes ----------

class Changes:
    def __init__(self):
        self.items = []   # (shown path, real path, before, after); after None means delete
        self.notes = []
        self.record = None

    def add(self, path: Path, before, after) -> None:
        if before != after:
            self.items.append((path, path.resolve(), before, after))

    def diff(self) -> str:
        out = []
        for shown, real, before, after in self.items:
            if real != shown.parent.resolve() / shown.name:
                out.append("# %s is a link. The real file is %s\n" % (shown, real))
            old = (before or b"").decode("utf-8", "replace").splitlines(keepends=True)
            new = (after or b"").decode("utf-8", "replace").splitlines(keepends=True)
            for line in difflib.unified_diff(
                    old, new, "/dev/null" if before is None else str(shown),
                    "/dev/null" if after is None else str(shown)):
                out.append(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n")
            if not old and not new:
                out.append("# %s empty file %s\n" % ("remove" if after is None else "create", shown))
        return "".join(out)


def names_in_use(target: Target):
    """Agent names declared by other files in the same agents folder."""
    ours = {target.agent(name) for name in AGENTS}
    found = {}
    if target.agents.is_dir():
        for path in sorted(target.agents.rglob("*.md")):
            if path in ours or not path.is_file():
                continue
            text = path.read_bytes().decode("utf-8-sig", "replace").replace("\r\n", "\n")
            front = re.match(r"---\n(.*?)\n---", text, re.S)
            name = front and re.search(r"^name:[ \t]*[\"']?([^\"'\n#]+)", front.group(1), re.M)
            if name:
                found[name.group(1).strip()] = path
    return found


def plan_install(target: Target, reviewer_model=None) -> Changes:
    changes = Changes()
    old = target.record()
    model = reviewer_model or (old or {}).get("reviewer_model") or "opus"
    record = {"tool": NAME, "reviewer_model": model, "agents": {}, "claude_md": None,
              "created_dirs": list((old or {}).get("created_dirs", []))}

    taken = names_in_use(target)
    conflicts = ["%s already uses the name %s" % (taken[n], n) for n in AGENTS if n in taken]
    for name in AGENTS:
        path, new = target.agent(name), shipped_agent(name, model)
        ours = (old or {}).get("agents", {}).get(name)
        if path.is_symlink():
            conflicts.append("%s is a link" % path)
            continue
        current = read(path)
        if current is not None and ours is None:
            if current == new:
                changes.notes.append("%s was already there and is the same. It stays yours." % path)
            else:
                conflicts.append("%s already exists and is not from this tool" % path)
            continue
        if current is not None and sha(current) != ours:
            changes.notes.append("%s was edited after install. Your version stays." % path)
            record["agents"][name] = ours
            if name == "snoozey-reviewer":
                found = re.search(rb"^model:[ \t]*(opus|sonnet)[ \t]*\r?$", current, re.M)
                kept = found.group(1).decode() if found else (old or {}).get("reviewer_model", "opus")
                if kept != model:
                    changes.notes.append("So the reviewer stays on %s, not %s. Edit its model line yourself, "
                                         "or move the file away and run install again." % (kept, model))
                record["reviewer_model"] = kept
            continue
        record["agents"][name] = sha(new)
        changes.add(path, current, new)

    path = target.claude_md(old)
    target.keep_inside(path)
    before, block = read(path), shipped_block()
    if before is not None:
        try:
            before.decode("utf-8")
        except UnicodeDecodeError:
            raise Stop("%s is not UTF-8 text. Nothing was changed." % path)
    elif target.project:
        shared = target.agents_md_in_use()
        if shared:
            raise Stop(
                "This project uses %s and has no CLAUDE.md. By default, Claude Code stops reading "
                "AGENTS.md once a CLAUDE.md exists. Either install with --scope user, or first create "
                "a CLAUDE.md that imports your AGENTS.md (a line with @AGENTS.md), then run this again. "
                "Nothing was changed." % shared)
    span = find_block(before, path) if before is not None else None
    was = (old or {}).get("claude_md")
    if span is None:
        after, gap = add_block(before or b"", block)
        record["claude_md"] = {"path": target.claude_md_key(path), "created": before is None,
                               "gap": gap.decode(), "block": block_sha(block),
                               "original": None if before is None else sha(before)}
        changes.add(path, before, after)
    else:
        current = before[span[0]:span[1]]
        if was is None:
            if block_sha(current) != block_sha(block):
                conflicts.append("%s has a marked block that this tool has no record of" % path)
            else:
                changes.notes.append("The block in %s was already there and is the same. It stays." % path)
        elif block_sha(current) != was["block"]:
            changes.notes.append("The block in %s was edited after install. Your version stays." % path)
            record["claude_md"] = was
        elif block_sha(current) == block_sha(block):
            record["claude_md"] = was
        else:
            newline = b"\r\n" if b"\r\n" in before else b"\n"
            fresh = block.replace(b"\n", newline)
            if not current.endswith(b"\n"):
                fresh = fresh[:-len(newline)]
            record["claude_md"] = dict(was, block=block_sha(block))
            changes.add(path, before, before[:span[0]] + fresh + before[span[1]:])

    if conflicts:
        raise Stop("These are yours, so nothing was changed:\n  - " + "\n  - ".join(conflicts)
                   + "\nRename or move them, then run this again.")
    if target.project:
        personal = target.config / "CLAUDE.md"
        if personal.is_file() and START_LINE.search(personal.read_bytes()):
            changes.notes.append("The user-wide setup is also installed, so these rules will load twice here.")
    changes.record = record
    if old == record and not changes.items:
        changes.record = None
    return changes


def plan_uninstall(target: Target):
    """(changes, record, whether every byte we touched goes back to how it was)"""
    record = target.record()
    if record is None:
        return Changes(), None, True
    changes, exact = Changes(), True
    for name, ours in record["agents"].items():
        if name not in AGENTS:
            raise Stop("The install record lists an unknown agent: %s. Nothing was changed." % name)
        path = target.agent(name)
        if not os.path.lexists(str(path)):
            continue
        if path.is_symlink() or not path.is_file() or sha(path.read_bytes()) != ours:
            changes.notes.append("%s was changed after install, so it stays." % path)
            continue
        changes.add(path, path.read_bytes(), None)

    was = record["claude_md"]
    if was:
        path = target.claude_md(record)
        target.keep_inside(path)
        before = read(path)
        span = find_block(before, path) if before is not None else None
        if span is None:
            exact = exact and was["original"] == (None if before is None else sha(before))
            changes.notes.append("The block is already gone from %s." % path)
        else:
            if block_sha(before[span[0]:span[1]]) != was["block"]:
                exact = False
                changes.notes.append("The block in %s was edited. It is removed, and a backup keeps your edits." % path)
            after = remove_block(before, span, was["gap"].encode())
            if was["created"] and not after.strip() and not path.is_symlink():
                changes.add(path, before, None)
            else:
                exact = exact and was["original"] == sha(after)
                changes.add(path, before, after)
    return changes, record, exact


# ---------- making the changes ----------

def back_up(target: Target, items, made) -> list:
    folder = target.state / "backups"
    stamp, saved = time.strftime("%Y%m%d-%H%M%S"), []
    number = 0
    for shown, real, before, _ in items:
        if before is None:
            continue
        while True:
            copy = folder / ("%s-%02d-%s.bak" % (stamp, number, shown.name))
            number += 1
            if not copy.exists():
                break
        shutil.copy2(str(real), str(copy))
        made.append(copy)
        if copy.read_bytes() != before:
            raise Stop("%s changed while this was running. Run it again." % shown)
        saved.append(copy)
    return saved


def make_dirs(folder: Path, made: list) -> None:
    missing = []
    while not folder.exists():
        missing.append(folder)
        folder = folder.parent
    for path in reversed(missing):
        path.mkdir()
        made.append(path)


def apply(target: Target, changes: Changes, record) -> list:
    """Back up, then write everything. If any step fails, put it all back."""
    dirs, copies, done = [], [], []
    old_record, record_written = read(target.record_file), False
    ignore = target.state / ".gitignore"
    try:
        make_dirs(target.state / "backups", dirs)
        if any(after is not None for *_, after in changes.items):
            make_dirs(target.agents, dirs)
        if not ignore.exists():
            write_file(ignore, b"*\n")
            copies.append(ignore)
        saved = back_up(target, changes.items, copies)
        if record is not None:
            known = set(record["created_dirs"])
            if target.agents in dirs:
                known.add("agents")
            if target.base in dirs:
                known.add(".")
            record["created_dirs"] = sorted(known)
            write_file(target.record_file, (json.dumps(record, indent=2) + "\n").encode())
            record_written = True
        for shown, real, before, after in changes.items:
            if read(real) != before:
                raise Stop("%s changed while this was running. Run it again." % shown)
            if after is None:
                real.unlink()
            else:
                write_file(real, after)
            done.append((real, before))
        return saved
    except BaseException as error:
        left = []

        def undo(path, step):
            try:
                step()
            except Exception:
                left.append(str(path))

        for real, before in reversed(done):
            if before is not None:
                undo(real, lambda real=real, before=before: write_file(real, before))
            else:
                undo(real, lambda real=real: real.exists() and real.unlink())
        if record_written:
            if old_record is not None:
                undo(target.record_file, lambda: write_file(target.record_file, old_record))
            else:
                undo(target.record_file, lambda: target.record_file.exists() and target.record_file.unlink())
        for copy in copies:
            undo(copy, lambda copy=copy: copy.exists() and copy.unlink())
        for folder in reversed(dirs):
            undo(folder, lambda folder=folder: remove_if_empty(folder))
        if left:
            raise UndoFailed(error, left) from error
        raise


def remove_if_empty(folder: Path) -> None:
    if folder.is_dir() and not folder.is_symlink() and not any(folder.iterdir()):
        folder.rmdir()


def clean_up(target: Target, record, exact: bool) -> None:
    target.record_file.unlink()
    if exact:
        backups = target.state / "backups"
        if backups.is_dir():
            for path in backups.iterdir():
                if BACKUP_NAME.match(path.name) and path.is_file():
                    path.unlink()
        remove_if_empty(backups)
        ignore = target.state / ".gitignore"
        if not backups.exists() and ignore.is_file() and ignore.read_bytes() == b"*\n":
            ignore.unlink()
        remove_if_empty(target.state)
    if "agents" in record["created_dirs"]:
        remove_if_empty(target.agents)
    if "." in record["created_dirs"]:
        remove_if_empty(target.base)


# ---------- commands ----------

def show(changes: Changes) -> None:
    text = changes.diff()
    if text:
        print(text, end="")
    for note in changes.notes:
        print("Note: " + note)


def cmd_plan(target, args) -> int:
    changes = plan_install(target, args.reviewer_model)
    show(changes)
    if changes.items:
        print("\nDry run. Nothing was changed. %d file(s) would change, listed above." % len(changes.items))
        print("Install also keeps a record and backups in %s" % target.state)
    else:
        print("Nothing to change.")
    print("Settings files are never written.")
    return 0


def cmd_install(target, args) -> int:
    changes = plan_install(target, args.reviewer_model)
    show(changes)
    if changes.record is None:
        print("Already installed. Nothing to change.")
        return 0
    if not changes.items and not changes.record["agents"] and not changes.record["claude_md"]:
        print("Everything was already there. Nothing to change.")
        return 0
    saved = apply(target, changes, changes.record)
    print("\nInstalled. %d file(s) changed." % len(changes.items))
    for path in saved:
        print("Backup: %s" % path)
    print("Undo with: uninstall, using the same --scope.")
    return 0


def cmd_uninstall(target, args) -> int:
    changes, record, exact = plan_uninstall(target)
    if record is None:
        print("No install record in %s. Nothing to remove." % target.base)
        return 0
    show(changes)
    if args.dry_run:
        print("\nDry run. Nothing was changed.")
        return 0
    apply(target, changes, None)
    clean_up(target, record, exact)
    print("\nRemoved. %d file(s) changed." % len(changes.items))
    if not exact:
        print("Your CLAUDE.md has changed since install, so backups were kept in %s" % (target.state / "backups"))
    return 0


def overrides(target: Target) -> list:
    """Settings that change which model or effort the agents use. Read only."""
    keys = ("CLAUDE_CODE_SUBAGENT_MODEL_FORCE", "CLAUDE_CODE_EFFORT_LEVEL")
    out = ["%s is set in your shell" % key for key in keys if os.environ.get(key)]
    files = [target.config / "settings.json"]
    if target.project:
        files += [target.base / "settings.json", target.base / "settings.local.json"]
    for path in files:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            out.append("%s could not be read" % path)
            continue
        if not isinstance(data, dict):
            continue
        env = data.get("env") if isinstance(data.get("env"), dict) else {}
        out += ["%s is set in %s" % (key, path) for key in keys if env.get(key)]
        out += ["%s is set in %s" % (key, path) for key in ("availableModels", "maxEffortLevel") if key in data]
    return out


def cmd_status(target, args) -> int:
    record = target.record()
    print("Scope:  %s" % target.scope)
    print("Folder: %s" % target.base)
    print("Record: %s" % ("found" if record else "none, so not installed by this tool"))
    if record:
        print("Reviewer model at install: %s" % record["reviewer_model"])
    for name in AGENTS:
        path = target.agent(name)
        ours = (record or {}).get("agents", {}).get(name)
        if not os.path.lexists(str(path)):
            state = "missing" if ours else "not installed"
        elif ours is None:
            state = "there, but not from this tool"
        elif path.is_symlink() or not path.is_file() or sha(path.read_bytes()) != ours:
            state = "edited since install"
        else:
            state = "installed"
        print("  %-18s %s" % (name, state))
    path = target.claude_md(record)
    data = read(path)
    span = find_block(data, path) if data is not None else None
    was = (record or {}).get("claude_md")
    if span is None:
        state = "missing" if was else "not installed"
    elif was is None:
        state = "there, but not from this tool"
    else:
        state = "installed" if block_sha(data[span[0]:span[1]]) == was["block"] else "edited since install"
    print("  %-18s %s (%s)" % ("CLAUDE.md block", state, path))
    for line in overrides(target):
        print("Check: %s. It can change the model or effort the agents use." % line)
    return 0


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", default="plan", choices=("plan", "install", "status", "uninstall"))
    parser.add_argument("--scope", choices=("user", "project"), required=True,
                        help="user: every project. project: one project")
    parser.add_argument("--project", metavar="DIR", help="the project folder (default: this folder)")
    parser.add_argument("--reviewer-model", choices=("opus", "sonnet"),
                        help="use sonnet if your plan has no Opus (default: opus, or what you chose before)")
    parser.add_argument("--dry-run", action="store_true", help="show what install or uninstall would do")
    args = parser.parse_args(argv)
    if args.project and args.scope == "user":
        parser.error("--project only goes with --scope project")
    try:
        target = Target(args.scope, args.project)
        if args.command == "install" and args.dry_run:
            return cmd_plan(target, args)
        return {"plan": cmd_plan, "install": cmd_install,
                "status": cmd_status, "uninstall": cmd_uninstall}[args.command](target, args)
    except Stop as reason:
        print("Stopped. %s" % reason, file=sys.stderr)
        return 2
    except UndoFailed as failed:
        print("Stopped. %s. These could not be put back, so check them by hand:\n  - %s\n"
              "Backups of your files are in %s" % (failed.error, "\n  - ".join(failed.left),
                                                  target.state / "backups"), file=sys.stderr)
        return 1
    except OSError as error:
        print("Stopped. %s. Any change already made was put back." % error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
