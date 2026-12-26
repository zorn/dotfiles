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

This step is done when every comment and every bug has a yes or a no.

## 2. Log each escape

List the patterns first, with `~/.claude/skills/log-escape/scripts/escape_log.py patterns`, and reuse one that fits. The command fetches what other sessions logged. A pattern names the mistake, not the place: `swallowed-failure`, not `gh-call-in-preflight`. It is the right size when one check could catch every case of it.

```
~/.claude/skills/log-escape/scripts/escape_log.py add \
  --repo zorn/flick --pr 372 --caught-by copilot \
  --pattern swallowed-failure --summary "A failed fetch reads as no comments" \
  --link https://github.com/zorn/flick/pull/372#discussion_r123
```

- `--caught-by` is `copilot`, `person`, or `after-merge`. For `after-merge`, link the issue or the commit that fixed the bug, and pass `--pr` only when you know which pull request brought it in.
- `--description` is required for a new pattern: one line that says what the mistake is. The result then lists `other_patterns`. When one of them names the same mistake, tell the user, because the count is now split.
- `--fix-commit` marks code that came from a commit that fixed an earlier review finding.
- `--date` is the day the escape was caught. It defaults to today.

When the script fails, run the same command again. It does not log the same escape twice. When it says that a link is already logged, read the entry it shows. Pass `--same-link` only when yours is a different problem behind the same link. After a second failure, stop and give the user the error.

This step is done when every escape has a printed result.

## 3. Act on the verdict

Each result carries the pattern's `verdict`:

- **`logged`**: nothing to do.
- **`check-pending`**: a check was agreed but has not been recorded as shipped. Tell the user, in case it was forgotten.
- **`propose`**: the pattern has recurred enough to need a check.
- **`check-failed`**: the pattern escaped again although it has a check. Read that check, and propose a better one. When the pull request was opened before the check shipped, say so, because the check had no chance to run.

For `propose` and `check-failed`, read the escapes behind `links`. Then propose the first of these that would have caught them:

1. An automated check: a linter rule, a test, or a CI step.
2. A line in the `diff-review` skill. Word it generically, because that repo is public.
3. A line in the affected repo's `CODING_STANDARDS.md` or `AGENTS.md`.

Present the proposal with its evidence, and wait. Change nothing until the user agrees.

Record the answer as soon as it comes, so that no other session asks again. Pass the `state` from the result the user answered:

```
~/.claude/skills/log-escape/scripts/escape_log.py agree swallowed-failure "diff-review: Swallowed failure" --state 1a2b3c4d
~/.claude/skills/log-escape/scripts/escape_log.py decline swallowed-failure "too noisy to flag" --state 1a2b3c4d
```

When an agreed check merges, get the pattern's current row from `patterns`. If its `Agreed` still names that check, run the `agree` command again with `check` in place of `agree` and the row's `state`. If not, another session changed the answer, so ask the user first. From then on, the next escape of that pattern reads `check-failed`. A declined pattern stays quiet until it has four more occurrences. To withdraw an agreed check, decline it.

When the script says that the pattern has changed, show the user what it is now, and ask again. Never pass the new `state` with an answer the user gave to the old one, unless only the count moved.

This step is done when every proposal has a recorded answer, or is in front of the user.
