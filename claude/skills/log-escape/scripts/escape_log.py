#!/usr/bin/env python3
"""Record an escape in the review log, and say whether its pattern needs a check.

The log is a git repo holding two files. This script changes both and pushes, so
no agent edits them or counts by hand:

    escapes.jsonl  one JSON object per escape
    patterns.md    one table row per pattern

Set REVIEW_LOG_DIR to use a log other than ~/ProjectRepos/review-log.
"""

import argparse
import contextlib
import datetime
import fcntl
import functools
import hashlib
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
# proposal was declined. An agreed check has not shipped yet.
COLUMNS = ["Pattern", "Description", "Check", "Checked at", "Agreed", "Declined", "Declined at"]
# Occurrences before a pattern is worth a proposal.
THRESHOLD = 4
LOCK_SECONDS = 120
PUSH_ATTEMPTS = 3


def git(*args, **kwargs):
    # Prompts are off and time is capped, because a hung git holds the lock.
    return subprocess.run(["git", "-C", str(LOG_DIR), *args], check=True, capture_output=True,
                          text=True, timeout=60, env=git_env(), **kwargs).stdout


@functools.cache
def git_env():
    """The environment without variables, such as GIT_DIR, that name another repo."""
    names = subprocess.run(["git", "rev-parse", "--local-env-vars"], check=True,
                           capture_output=True, text=True).stdout.split()
    kept = {name: value for name, value in os.environ.items() if name not in names}
    return {**kept, "GIT_TERMINAL_PROMPT": "0"}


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


def update(change):
    """Apply a change to the log on the remote, then bring the local copy up to date.

    The commit is built and pushed without touching the local branch, index, or
    files. A run that fails or is killed leaves nothing there to clean up.
    """
    for attempts_left in reversed(range(PUSH_ATTEMPTS)):
        git("fetch", "-q", "origin", "main")
        base = git("rev-parse", "origin/main").strip()
        names = git("ls-tree", "--name-only", base).splitlines()
        missing = [name for name in (ESCAPES, PATTERNS) if name not in names]
        if len(missing) == 1:
            sys.exit(f"{missing[0]} is missing from the log. Restore it from git history first.")
        text = {name: "" if missing else git("show", f"{base}:{name}") for name in (ESCAPES, PATTERNS)}
        escapes = [json.loads(line) for line in text[ESCAPES].splitlines() if line.strip()]
        patterns = parse_patterns(text[PATTERNS])
        message, result = change(escapes, patterns)
        if message is None:
            break
        commit = build_commit(base, message, {
            ESCAPES: "".join(json.dumps(escape) + "\n" for escape in escapes),
            PATTERNS: format_patterns(patterns),
        })
        try:
            git("push", "-q", "origin", f"{commit}:refs/heads/main")
            break
        except subprocess.CalledProcessError:
            # Another machine may have pushed first, so start again from its log.
            if not attempts_left:
                raise
    refresh_local_copy()
    return result


def build_commit(base, message, files):
    entries = git("ls-tree", base).splitlines()
    kept = [entry for entry in entries if entry.split("\t")[1] not in files]
    for name, text in files.items():
        blob = git("hash-object", "-w", "--stdin", input=text).strip()
        kept.append(f"100644 blob {blob}\t{name}")
    tree = git("mktree", input="\n".join(kept) + "\n").strip()
    return git("commit-tree", tree, "-p", base, "-m", message).strip()


def refresh_local_copy():
    try:
        # During a rebase HEAD is detached, and a merge would move it. A branch
        # switched between these two commands is fast-forwarded instead of main.
        # That is accepted, because no commit is lost.
        if git("branch", "--show-current").strip() == "main":
            git("merge", "-q", "--ff-only", "origin/main")
            return
    except subprocess.SubprocessError:
        pass
    print(f"The log on GitHub is current, but {LOG_DIR} is out of date, "
          "because it holds local work.", file=sys.stderr)


def parse_patterns(text):
    """The table's rows by pattern name, each a dict keyed by column."""
    rows = [[cell.strip() for cell in line.strip("|").split("|")]
            for line in text.splitlines() if line.startswith("|")]
    # The first two rows are the header and its rule.
    return {row[0]: dict(zip(COLUMNS, row)) for row in rows[2:]}


def format_patterns(patterns):
    rows = [COLUMNS, ["---"] * len(COLUMNS)]
    rows += [[row[column] for column in COLUMNS] for _, row in sorted(patterns.items())]
    return "# Patterns\n\nThe log-escape script rewrites this file, so a note outside the table is lost.\n\n" + "".join("| " + " | ".join(row) + " |\n" for row in rows)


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
    if row["Agreed"]:
        return "check-pending"
    if row["Declined at"]:
        if count - int(row["Declined at"]) < THRESHOLD:
            return "logged"
        return "check-failed" if row["Check"] else "propose"
    if row["Check"]:
        return "check-failed" if count > int(row["Checked at"]) else "logged"
    return "propose" if count >= THRESHOLD else "logged"


def state(row, count):
    """A token that changes whenever the pattern does, so a late answer is refused."""
    return hashlib.sha256(json.dumps([row, count]).encode()).hexdigest()[:8]


def report(escapes, row, **extra):
    groups = occurrences(escapes, row["Pattern"])
    return {
        **row, **extra, "occurrences": len(groups), "verdict": verdict(row, len(groups)),
        "state": state(row, len(groups)),
        "links": [escape["link"] for group in groups.values() for escape in group],
    }


def add(args, escapes, patterns):
    same_link = [escape for escape in escapes if escape["link"] == args.link]
    if any(escape["pattern"] == args.pattern for escape in same_link):
        return None, report(escapes, patterns[args.pattern], recorded=False)
    if same_link and not args.same_link:
        logged = "".join(f"\n  {escape['pattern']}: {escape['summary']}" for escape in same_link)
        sys.exit(f"This link is already logged. Pass --same-link if yours is another problem:{logged}")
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
    return f"Log {args.pattern} in {args.repo}", report(escapes, patterns[args.pattern], **extra)


def record_answer(args, escapes, patterns):
    """Record that a check was agreed or has shipped, or that a proposal was declined."""
    if args.pattern not in patterns:
        sys.exit(f"{args.pattern} is not a pattern in the log")
    row, text = patterns[args.pattern], cell(args.text)
    count = len(occurrences(escapes, args.pattern))
    current = verdict(row, count)
    answered = {
        "agree": row["Agreed"] == text,
        "check": row["Check"] == text and not row["Agreed"] and not row["Declined"],
        "decline": row["Declined"] == text,
    }[args.command]
    if args.state != state(row, count):
        if answered:
            # An earlier try was pushed, although git reported an error.
            return None, report(escapes, row)
        now = json.dumps(report(escapes, row), indent=2)
        sys.exit(f"{args.pattern} has changed since that state. Nothing was recorded. It is now:\n{now}")
    # A check can ship without a proposal, so only the other two need one open.
    if args.command != "check" and current not in ("propose", "check-failed", "check-pending"):
        sys.exit(f"{args.pattern} has no open proposal to {args.command}")
    before = dict(row)
    row |= {"Agreed": "", "Declined": "", "Declined at": ""}
    if args.command == "agree":
        row["Agreed"] = text
    elif args.command == "decline":
        row |= {"Declined": text, "Declined at": str(count)}
    else:
        # An escape logged between the merge and this answer counts as older
        # than the check. That is accepted, because the next one is raised.
        row |= {"Check": text, "Checked at": str(count)}
    message = f"Record {args.command} for {args.pattern}" if row != before else None
    return message, report(escapes, row)


def list_patterns(_args, escapes, patterns):
    return None, [report(escapes, row) for row in patterns.values()]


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
    command.add_argument("--same-link", action="store_true")
    command.add_argument("--fix-commit", action="store_true")
    command.add_argument("--date", type=iso_date, default=datetime.date.today().isoformat())
    for name, meaning in (("agree", "the check that will catch it"),
                          ("check", "the check that now catches it"), ("decline", "why not")):
        command = commands.add_parser(name)
        command.set_defaults(run=record_answer)
        command.add_argument("pattern")
        command.add_argument("text", help=meaning)
        command.add_argument("--state", required=True, help="from the result being answered")
    commands.add_parser("patterns").set_defaults(run=list_patterns)
    args = parser.parse_args()
    if args.command == "add" and args.pr is None and args.caught_by != "after-merge":
        parser.error("--pr is required unless --caught-by is after-merge")
    return args


def main():
    args = parse_args()
    try:
        with locked_log():
            result = update(functools.partial(args.run, args))
    except subprocess.SubprocessError as error:
        detail = (getattr(error, "stderr", None) or str(error)).strip()
        sys.exit(f"{detail}\nThe log may not have been updated. Run the same command again.")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    sys.exit(main())
