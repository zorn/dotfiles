---
name: log-escape
description: Log an escape, a real defect that the pre-PR review missed, and propose a check once its pattern recurs. Use when a bug turns up after merge that a review could have caught, when working review comments outside /implement, and when another skill has escapes to log.
license: MIT
---

An **escape** is a real problem that the pre-PR review could have caught from the diff and the repo alone. Logging each one shows which kinds of miss recur, so that a check can catch the next one.

The log is a private repo at `~/ProjectRepos/review-log`. Change it only through the script, which commits and pushes each entry.

## 1. Decide what is an escape

Take each review comment, or the bug you were given, and apply the definition:

- **Log** a comment you confirmed as a real problem, from Copilot or a person, whether or not the fix has landed. Log a bug found after merge.
- **Leave out** a nit, a declined comment, and anything `/diff-review` or `/code-review` caught before the pull request opened. Leave out a finding that needed outside context, such as product intent, an unwritten preference, or production data.

When you cannot say which line of the diff or the repo gives the problem away, leave it out. A loose reading turns the log into a list of everything a reviewer said.

This step is done when every comment has a yes or a no.

## 2. Log each escape

Read `~/ProjectRepos/review-log/patterns.md` first, and reuse a pattern when one fits. A pattern names the mistake, not the place: `swallowed-failure`, not `gh-call-in-preflight`. It is the right size when one check could catch every case of it.

```
~/.claude/skills/log-escape/scripts/escape_log.py add \
  --repo zorn/flick --pr 372 --caught-by copilot \
  --pattern swallowed-failure --summary "A failed fetch reads as no comments" \
  --link https://github.com/zorn/flick/pull/372#discussion_r123
```

- `--caught-by` is `copilot`, `person`, or `after-merge`. For `after-merge`, link the issue or the commit that fixed the bug, and pass `--pr` only when you know which pull request brought it in.
- `--description` is required for a new pattern: one line that says what the mistake is.
- `--fix-commit` marks code that came from a commit that fixed an earlier review finding.
- `--date` is the day it was caught, when that is not today.

When the script fails, run the same command again. It does not log an escape twice.

This step is done when every escape has a printed result.

## 3. Act on the verdict

Each result carries the pattern's `verdict`:

- **`logged`**: nothing to do.
- **`propose`**: the pattern has recurred enough to need a check.
- **`check-failed`**: the pattern escaped again although it has a check. Read that check, and propose a better one. When the pull request was opened before the check shipped, say so, because the check had no chance to run.

For `propose` and `check-failed`, read the escapes behind `links`. Then propose the first of these that would have caught them:

1. An automated check: a linter rule, a test, or a CI step.
2. A line in the `diff-review` skill. Word it generically, because that repo is public.
3. A line in the affected repo's `CODING_STANDARDS.md` or `AGENTS.md`.

Present the proposal with its evidence, and wait. Change nothing until the user agrees.

Record a no at once, and a yes when the check has merged:

```
escape_log.py check swallowed-failure "diff-review: Swallowed failure"
escape_log.py decline swallowed-failure "too noisy to flag"
```

A declined pattern stays quiet until it has recurred as often again.
