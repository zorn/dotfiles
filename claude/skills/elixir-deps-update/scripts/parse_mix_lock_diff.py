#!/usr/bin/env python3
"""
Parse a git/gh diff and extract mix.lock dependency version changes.

Usage:
    gh pr diff <pr-url> | python3 parse_mix_lock_diff.py
    git diff main -- mix.lock | python3 parse_mix_lock_diff.py
    python3 parse_mix_lock_diff.py path/to/diff.txt

Output: JSON list of {package, app, lockfile, source, old_version,
new_version, status, compare_url} objects.

`package` is the Hex registry name - the one diff.hex.pm and hexdocs key
off, so it is the one to build links from. `app` is the lock's own key
(the OTP application name). They match for the vast majority of packages;
the field is kept separate for the ones where they don't.

`lockfile` is the path of the mix.lock the change is in. An umbrella can
have several, and the same package can change differently in each.

`source` is "hex" or "git", from the new entry, or from the old one when
the dependency was removed. A git entry's version is its tag, or the first
seven characters of its commit when it pins no tag or the tag did not
change. `compare_url` is GitHub's compare view for a git bump, and null for
everything else.

`status` is "bumped", "added", "removed", or "switched". A switched
dependency moved between Hex and git, or to another git URL, so its two
versions come from different places and no diff link covers both.

Only reports packages that actually changed - unchanged mix.lock entries
(e.g. lines reformatted by `mix deps.get` without a version change) are
skipped.

Any changed line that is neither an entry this understands nor the map's
own braces is reported on stderr rather than dropped, so a mix.lock format
change fails loudly instead of masquerading as "no dependencies changed".
"""
import sys
import re
import json
from urllib.parse import quote

# Matches a mix.lock entry line. Mix has emitted two separator styles over
# time and both are still in the wild, so accept either:
#   -  "earmark" => {:hex, :earmark, "1.4.48", "f2d4...", [:mix], [], "hexpm", "..."},
#   +  "earmark": {:hex, :earmark, "1.4.49", "a1b2...", [:mix], [], "hexpm", "..."},
#   +  "daisyui": {:git, "https://github.com/...", "42c7...", [tag: "v5.8.3", depth: 1]},
ENTRY_START = r'^([+-])\s*"([^"]+)"\s*(?:=>|:)\s*'
HEX_LINE_RE = re.compile(ENTRY_START + r'\{:hex,\s*:([\w.]+),\s*"([^"]+)"')
GIT_LINE_RE = re.compile(ENTRY_START + r'\{:git,\s*"([^"]+)",\s*"([0-9a-f]+)",\s*\[(.*)\]\}')
TAG_RE = re.compile(r'(?:^|,\s*)tag:\s*"([^"]+)"')

# A changed line that carries no dependency: blank, or the map's own braces.
EMPTY_LINE_RE = re.compile(r"^[+-]\s*(?:%\{|\}|%\{\})?\s*$")

# The path in a `diff --git` header. Git's prefix is a/ and b/ by default, but
# diff.mnemonicPrefix changes the letters. The header names the path twice, so
# matching the repeat finds where a path that holds spaces begins.
LOCK_HEADER_RE = re.compile(
    r'^diff --git "?(?:[a-z]/)?((?:.*/)?mix\.lock)"? "?(?:[a-z]/)?\1"?$'
)
# A renamed lock file has two different paths. Take the new one.
RENAMED_HEADER_RE = re.compile(r'\s"?(?:[a-z]/)?((?:\S*/)?mix\.lock)"?$')
GITHUB_RE = re.compile(r"^(?:https://|git://|ssh://git@|git@)github\.com[/:]([^/]+/[^/]+?)(?:\.git)?/?$")


def split_lockfiles(diff_text: str) -> dict:
    """Map each mix.lock path in the diff to the lines of its own diff."""
    hunks = {}
    current = None
    saw_file_header = False
    for line in diff_text.splitlines():
        if line.startswith("diff --git"):
            saw_file_header = True
            line = line.rstrip()
            header = LOCK_HEADER_RE.match(line) or RENAMED_HEADER_RE.search(line)
            current = hunks.setdefault(header.group(1), []) if header else None
            continue
        if current is not None:
            current.append(line)

    # A bare `git diff -- mix.lock` still carries a `diff --git` header, but a
    # hand-trimmed hunk pasted in by itself may not. Fall back to treating the
    # whole input as the hunk rather than returning nothing.
    if not saw_file_header and diff_text.strip():
        return {"mix.lock": diff_text.splitlines()}
    return hunks


def parse_entry(line: str):
    """Return (sign, app, entry) for a lock line, or None."""
    match = HEX_LINE_RE.match(line)
    if match:
        sign, app, name, version = match.groups()
        return sign, app, {"source": "hex", "package": name, "url": None, "version": version, "commit": None}
    match = GIT_LINE_RE.match(line)
    if match:
        sign, app, url, commit, options = match.groups()
        tag = TAG_RE.search(options)
        version = tag.group(1) if tag else commit[:7]
        return sign, app, {"source": "git", "package": app, "url": url, "version": version, "commit": commit}
    return None


def github_repo(url: str):
    match = GITHUB_RE.match(url)
    return match.group(1).lower() if match else None


def same_origin(old: dict, new: dict) -> bool:
    if old["source"] != new["source"]:
        return False
    if old["source"] == "hex":
        return old["package"] == new["package"]
    # The same GitHub repo can be written as several URLs.
    return old["url"] == new["url"] or (
        github_repo(old["url"]) is not None and github_repo(old["url"]) == github_repo(new["url"])
    )


def describe(app: str, lockfile: str, old, new):
    """Return the change between two entries for one app, or None."""
    entry = new or old
    change = {
        "package": entry["package"],
        "app": app,
        "lockfile": lockfile,
        "source": entry["source"],
        "old_version": old and old["version"],
        "new_version": new and new["version"],
        "status": "added" if not old else "removed",
        "compare_url": None,
    }
    if not (old and new):
        return change
    if not same_origin(old, new):
        change["status"] = "switched"
        return change
    if old["version"] == new["version"] and old["commit"] == new["commit"]:
        return None  # just reformatted - not a real change
    change["status"] = "bumped"
    if new["source"] == "git":
        if old["version"] == new["version"]:
            # The tag was moved upstream, so only the commits tell them apart.
            change["old_version"], change["new_version"] = old["commit"][:7], new["commit"][:7]
        repo = GITHUB_RE.match(new["url"])
        if repo:
            # A tag can hold characters such as # that would end the URL early.
            old_ref, new_ref = quote(change["old_version"]), quote(change["new_version"])
            change["compare_url"] = f"https://github.com/{repo.group(1)}/compare/{old_ref}...{new_ref}"
    return change


def parse_changes(lines, lockfile: str = "mix.lock"):
    """Return (changes, unparsed lines) for one lock file's diff."""
    old_entries, new_entries, unparsed = {}, {}, []
    for line in lines:
        # Skip the diff metadata lines (+++ / --- headers) which also start with +/-
        if not line.startswith(("+", "-")) or line.startswith(("+++", "---")):
            continue
        parsed = parse_entry(line)
        if parsed:
            sign, app, entry = parsed
            (old_entries if sign == "-" else new_entries)[app] = entry
        elif not EMPTY_LINE_RE.match(line):
            unparsed.append(f"{lockfile}: {line.strip()}")

    changes = [
        describe(app, lockfile, old_entries.get(app), new_entries.get(app))
        for app in sorted(set(old_entries) | set(new_entries))
    ]
    return [change for change in changes if change], unparsed


def main():
    if len(sys.argv) > 1:
        with open(sys.argv[1], "r") as f:
            diff_text = f.read()
    else:
        diff_text = sys.stdin.read()

    hunks = split_lockfiles(diff_text)
    changes, unparsed = [], []
    for lockfile, lines in hunks.items():
        file_changes, file_unparsed = parse_changes(lines, lockfile)
        changes += file_changes
        unparsed += file_unparsed

    if unparsed:
        print(
            f"warning: {len(unparsed)} changed mix.lock line(s) did not parse, so the "
            "output leaves them out - the mix.lock format may have changed:",
            file=sys.stderr,
        )
        for line in unparsed[:5]:
            print(f"  {line[:120]}", file=sys.stderr)
        if len(unparsed) > 5:
            print(f"  ... and {len(unparsed) - 5} more", file=sys.stderr)

    if not hunks:
        print(
            "warning: the input holds no mix.lock diff - run git diff from the "
            "project's own directory.",
            file=sys.stderr,
        )
    elif not changes and not unparsed:
        print("note: no mix.lock version changes found in the diff.", file=sys.stderr)

    print(json.dumps(changes, indent=2))


if __name__ == "__main__":
    main()
