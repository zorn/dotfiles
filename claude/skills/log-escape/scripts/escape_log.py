#!/usr/bin/env python3
"""Record an escape in the review log, and say whether its pattern needs a check.

The log is a git repo holding two files. This script writes both, then commits
and pushes, so no agent edits them or counts by hand:

    escapes.jsonl  one JSON object per escape
    patterns.md    one table row per pattern

Set REVIEW_LOG_DIR to use a log other than ~/ProjectRepos/review-log.
"""

import argparse
import contextlib
import datetime
import fcntl
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

LOG_DIR = Path(os.environ.get("REVIEW_LOG_DIR") or Path.home() / "ProjectRepos/review-log")
ESCAPES, PATTERNS = "escapes.jsonl", "patterns.md"
# Each "at" column holds the occurrence count when the check shipped or the
# proposal was declined. A check with no count is agreed but has not shipped.
COLUMNS = ["Pattern", "Description", "Check", "Checked at", "Declined", "Declined at"]
# Occurrences before a pattern is worth a proposal.
THRESHOLD = 4
LOCK_SECONDS = 120
PUSH_ATTEMPTS = 3


def git(*args):
    # Prompts are off and time is capped, because a hung git holds the lock.
    return subprocess.run(["git", "-C", str(LOG_DIR), *args], check=True, capture_output=True,
                          text=True, timeout=60, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}).stdout


@contextlib.contextmanager
def locked_log():
    """Hold the log against other agents on this machine."""
    if not (LOG_DIR / ".git").is_dir():
        sys.exit(f"No log at {LOG_DIR}. Run: gh repo clone zorn/review-log {LOG_DIR}")
    with (LOG_DIR / ".git/escape-log.lock").open("w") as lock:
        # The lock goes with the process, so a killed agent never leaves it held.
        deadline = time.monotonic() + LOCK_SECONDS
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    sys.exit("Another agent has held the log too long. Nothing was logged.")
                time.sleep(0.05)
        yield


def changed():
    return git("status", "--porcelain", "--untracked-files=no")


def update(change):
    """Apply a change to the latest log and push it, or leave the log as it was.

    A failed push undoes the commit. A commit left behind would conflict with
    entries from another machine, and block every later run.
    """
    if not git("branch", "--show-current"):
        sys.exit(f"{LOG_DIR} is not on a branch, so a rebase may be in progress. Nothing was logged.")
    if changed():
        sys.exit(f"{LOG_DIR} has uncommitted changes, from a hand edit or a run that was killed. "
                 f"Nothing was logged. Read them with: git -C {LOG_DIR} diff HEAD\n"
                 f"To discard them: git -C {LOG_DIR} restore --staged --worktree {ESCAPES} {PATTERNS}")
    for attempts_left in reversed(range(PUSH_ATTEMPTS)):
        git("pull", "-q", "--ff-only")
        if git("rev-list", "@{upstream}..HEAD"):
            # An earlier run was killed between its commit and its push.
            git("push", "-q")
        message, result = change()
        if not changed():
            return result
        try:
            git("commit", "-q", "-m", message, "--", ESCAPES, PATTERNS)
        except subprocess.SubprocessError:
            git("restore", "--staged", "--worktree", "--", ESCAPES, PATTERNS)
            raise
        try:
            git("push", "-q")
            return result
        except subprocess.SubprocessError:
            # Unlike --hard, --keep refuses to touch an uncommitted edit.
            git("reset", "-q", "--keep", "HEAD~1")
            if not attempts_left:
                raise


def read_escapes():
    return [json.loads(line) for line in (LOG_DIR / ESCAPES).read_text().splitlines()]


def read_patterns():
    """The table's rows by pattern name, each a dict keyed by column."""
    lines = (LOG_DIR / PATTERNS).read_text().splitlines()
    rows = [[cell.strip() for cell in line.strip("|").split("|")]
            for line in lines if line.startswith("|")]
    # The first two rows are the header and its rule.
    return {row[0]: dict(zip(COLUMNS, row)) for row in rows[2:]}


def write_patterns(patterns):
    rows = [COLUMNS, ["---"] * len(COLUMNS)]
    rows += [[row[column] for column in COLUMNS] for _, row in sorted(patterns.items())]
    (LOG_DIR / PATTERNS).write_text(
        "# Patterns\n\n" + "".join("| " + " | ".join(row) + " |\n" for row in rows))


def cell(text):
    """Text that fits in one table cell."""
    return " ".join(text.replace("|", "/").split())


def occurrences(escapes, pattern):
    """A pattern's escapes by occurrence: one pull request, or one bug found after merge."""
    groups = {}
    for escape in escapes:
        if escape["pattern"] == pattern:
            after_merge = escape["caught_by"] == "after-merge"
            key = escape["link"] if after_merge else (escape["repo"], escape["pr"])
            groups.setdefault(key, []).append(escape)
    return groups


def verdict(row, count):
    """What a pattern's count calls for, given the last answer it got."""
    if row["Declined at"]:
        if count - int(row["Declined at"]) < THRESHOLD:
            return "logged"
        return "check-failed" if row["Check"] else "propose"
    if row["Check"] and not row["Checked at"]:
        return "check-pending"
    if row["Check"]:
        return "check-failed" if count > int(row["Checked at"]) else "logged"
    return "propose" if count >= THRESHOLD else "logged"


def report(escapes, row, **extra):
    groups = occurrences(escapes, row["Pattern"])
    return {
        **row, **extra, "occurrences": len(groups), "verdict": verdict(row, len(groups)),
        "links": [escape["link"] for group in groups.values() for escape in group],
    }


def add(args):
    escapes, patterns = read_escapes(), read_patterns()
    for escape in escapes:
        if escape["link"] == args.link:
            return None, report(escapes, patterns[escape["pattern"]], recorded=False)
    extra = {"recorded": True}
    if args.pattern not in patterns:
        others = {name: row["Description"] for name, row in patterns.items()}
        if not args.description:
            known = "".join(f"\n  {name}: {text}" for name, text in others.items())
            sys.exit(f"{args.pattern} is a new pattern. Pass --description, or use one of these:{known}")
        extra["other_patterns"] = others
        patterns[args.pattern] = dict.fromkeys(COLUMNS, "") | {
            "Pattern": args.pattern, "Description": cell(args.description)}

    escapes.append({
        "date": args.date, "repo": args.repo, "pr": args.pr, "caught_by": args.caught_by,
        "pattern": args.pattern, "summary": args.summary, "link": args.link,
        "fix_commit": args.fix_commit,
    })
    (LOG_DIR / ESCAPES).write_text("".join(json.dumps(e) + "\n" for e in escapes))
    write_patterns(patterns)
    return f"Log {args.pattern} in {args.repo}", report(escapes, patterns[args.pattern], **extra)


def record_answer(args):
    """Record that a check was agreed or has shipped, or that a proposal was declined."""
    escapes, patterns = read_escapes(), read_patterns()
    if args.pattern not in patterns:
        sys.exit(f"{args.pattern} is not a pattern in the log")
    row, text = patterns[args.pattern], cell(args.text)
    count, extra = len(occurrences(escapes, args.pattern)), {}
    if args.command == "decline":
        if row["Declined"] == text:
            return None, report(escapes, row)
        if verdict(row, count) not in ("propose", "check-failed"):
            sys.exit(f"{args.pattern} has no open proposal to decline. Its row now reads: {row}")
        row |= {"Declined": text, "Declined at": str(count)}
    else:
        if row["Check"] not in ("", text):
            extra["replaced"] = row["Check"]
        shipped = args.command == "check"
        row |= {"Check": text, "Checked at": str(count) if shipped else "",
                "Declined": "", "Declined at": ""}
    write_patterns(patterns)
    return f"Record {args.command} for {args.pattern}", report(escapes, row, **extra)


def list_patterns(_args):
    escapes = read_escapes()
    return None, [report(escapes, row) for row in read_patterns().values()]


def matching(pattern, example):
    def parse(text):
        if not re.fullmatch(pattern, text):
            raise argparse.ArgumentTypeError(f"{text!r} should look like {example}")
        return text
    return parse


def iso_date(text):
    return datetime.date.fromisoformat(text).isoformat()


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("add")
    command.set_defaults(run=add)
    command.add_argument("--repo", required=True, type=matching(r"[\w.-]+/[\w.-]+", "zorn/flick"))
    command.add_argument("--pr", type=int)
    command.add_argument("--caught-by", required=True, choices=["copilot", "person", "after-merge"])
    command.add_argument("--pattern", required=True,
                         type=matching(r"[a-z0-9]+(-[a-z0-9]+)*", "stale-read"))
    command.add_argument("--description")
    command.add_argument("--summary", required=True)
    command.add_argument("--link", required=True)
    command.add_argument("--fix-commit", action="store_true")
    command.add_argument("--date", type=iso_date, default=datetime.date.today().isoformat())
    for name, meaning in (("agree", "the check that will catch it"),
                          ("check", "the check that now catches it"), ("decline", "why not")):
        command = commands.add_parser(name)
        command.set_defaults(run=record_answer)
        command.add_argument("pattern")
        command.add_argument("text", help=meaning)
    commands.add_parser("patterns").set_defaults(run=list_patterns)
    args = parser.parse_args()
    if args.command == "add" and args.pr is None and args.caught_by != "after-merge":
        parser.error("--pr is required unless --caught-by is after-merge")
    return args


def main():
    args = parse_args()
    try:
        with locked_log():
            result = update(lambda: args.run(args))
    except subprocess.SubprocessError as error:
        detail = (getattr(error, "stderr", None) or str(error)).strip()
        sys.exit(f"{detail}\nThe log may not be saved. Run the same command again.")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    sys.exit(main())
