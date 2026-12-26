#!/usr/bin/env python3
"""Record an escape in the review log, and say whether its pattern is due a check.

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
# Each "at" column holds the pattern's occurrence count when that answer came.
COLUMNS = ["Pattern", "Description", "Check", "Checked at", "Declined", "Declined at"]
# Occurrences before a pattern is worth a proposal.
THRESHOLD = 4
LOCK_SECONDS = 120


def git(*args):
    # Prompts are off and time is capped, because a hung git holds the lock.
    return subprocess.run(["git", "-C", str(LOG_DIR), *args], check=True, capture_output=True,
                          text=True, timeout=60, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"}).stdout


@contextlib.contextmanager
def locked_log():
    """Hold the log for one change, starting from what is on the remote."""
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
        if git("status", "--porcelain"):
            sys.exit(f"{LOG_DIR} has uncommitted changes. Nothing was logged.")
        try:
            git("pull", "-q", "--rebase")
        except subprocess.SubprocessError:
            # Does nothing when the pull failed before it began a rebase.
            subprocess.run(["git", "-C", str(LOG_DIR), "rebase", "--abort"], capture_output=True)
            raise
        yield
        # Also sends a commit that an earlier run could not push.
        git("push", "-q")


def read_escapes():
    path = LOG_DIR / ESCAPES
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def read_patterns():
    """The table's rows by pattern name, each a dict keyed by column."""
    path = LOG_DIR / PATTERNS
    lines = path.read_text().splitlines() if path.exists() else []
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
    """The escapes of a pattern, grouped by what counts as one occurrence.

    That is a pull request, however many comments it drew, or one bug found
    after merge.
    """
    groups = {}
    for escape in escapes:
        if escape["pattern"] == pattern:
            after_merge = escape["caught_by"] == "after-merge"
            key = escape["link"] if after_merge else (escape["repo"], escape["pr"])
            groups.setdefault(key, []).append(escape)
    return groups


def commit(message):
    try:
        git("add", ESCAPES, PATTERNS)
        git("commit", "-q", "-m", message)
    except subprocess.SubprocessError:
        git("reset", "-q", "--hard")
        raise


def verdict(row, count):
    """What a pattern's count calls for, given the last answer it got."""
    if row["Declined at"]:
        if count - int(row["Declined at"]) < THRESHOLD:
            return "logged"
        return "check-failed" if row["Check"] else "propose"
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
    if any((e["link"], e["pattern"]) == (args.link, args.pattern) for e in escapes):
        return report(escapes, patterns[args.pattern], recorded=False)
    if args.pattern not in patterns:
        if not args.description:
            known = "".join(f"\n  {n}: {row['Description']}" for n, row in sorted(patterns.items()))
            sys.exit(f"{args.pattern} is a new pattern. Pass --description, or use one of these:{known}")
        patterns[args.pattern] = dict.fromkeys(COLUMNS, "") | {
            "Pattern": args.pattern, "Description": cell(args.description)}

    escapes.append({
        "date": args.date, "repo": args.repo, "pr": args.pr, "caught_by": args.caught_by,
        "pattern": args.pattern, "summary": args.summary, "link": args.link,
        "fix_commit": args.fix_commit,
    })
    (LOG_DIR / ESCAPES).write_text("".join(json.dumps(e) + "\n" for e in escapes))
    write_patterns(patterns)
    commit(f"Log {args.pattern} in {args.repo}")
    return report(escapes, patterns[args.pattern], recorded=True)


def answer(args):
    """Record that a pattern got a check, or that its proposal was declined."""
    escapes, patterns = read_escapes(), read_patterns()
    if args.pattern not in patterns:
        sys.exit(f"{args.pattern} is not a pattern in the log")
    row, count = patterns[args.pattern], str(len(occurrences(escapes, args.pattern)))
    if args.command == "check":
        row |= {"Check": cell(args.text), "Checked at": count, "Declined": "", "Declined at": ""}
    else:
        row |= {"Declined": cell(args.text), "Declined at": count}
    write_patterns(patterns)
    commit(f"Record the {args.command} for {args.pattern}")
    return report(escapes, row)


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
    for name, meaning in (("check", "what now catches the pattern"), ("decline", "why not")):
        command = commands.add_parser(name)
        command.set_defaults(run=answer)
        command.add_argument("pattern")
        command.add_argument("text", help=meaning)
    args = parser.parse_args()
    if args.command == "add" and args.pr is None and args.caught_by != "after-merge":
        parser.error("--pr is required unless --caught-by is after-merge")
    return args


def main():
    args = parse_args()
    try:
        with locked_log():
            result = args.run(args)
    except subprocess.SubprocessError as error:
        detail = (getattr(error, "stderr", None) or str(error)).strip()
        sys.exit(f"{detail}\nThe log may not be saved. Run the same command again.")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    sys.exit(main())
