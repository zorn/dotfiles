---
name: log-escape
description: Log an escape, a real defect that the pre-PR review missed, and propose a check once its pattern recurs. Use when a bug turns up after merge that a review could have caught, when working review comments outside /implement, and when another skill has escapes to log.
license: MIT
---

An **escape** is a real problem that the pre-PR review could have caught from the diff and the repo alone. Logging each one shows which kinds of miss recur, so that a check can catch the next one.

The log is a private repo at `~/ProjectRepos/review-log`. Change it only through the script, which commits and pushes each entry.

## 1. Decide what is an escape

Take each review comment, or the bug you were given, and apply the definition:

- **Log** a comment from Copilot or a person that you confirmed as a real problem, whether or not the fix has landed. Log a bug found after merge.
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

- `--caught-by` is `copilot`, `person`, or `after-merge`. For `after-merge`, link the bug's issue. Link the commit that fixed it only when there is no issue, so that two sessions do not count one bug twice. Pass `--pr` only when you know which pull request brought it in.
- `--description` is required for a new pattern: one line that says what the mistake is. The result then lists `other_patterns`. When one of them names the same mistake, tell the user, because the count is now split.
- `--fix-commit` marks code that came from a commit that fixed an earlier review finding.
- `--date` is the day the escape was caught. It defaults to today.

When the result lists `same_link`, the link was logged before. If an entry there is the same problem in other words, tell the user, because it may now count twice.

When the script fails, run the same command again. It does not log the same escape twice. After a second failure, stop and give the user the error.

This step is done when every escape has a printed result.

## 3. Act on the verdict

Each result carries the pattern's `verdict`:

- **`logged`**: nothing to do.
- **`propose`**: the pattern has recurred enough to need a check.
- **`check-failed`**: the pattern escaped again although it has a check. Read that check, and propose a better one. When it was never built, say so, and build it as described below. When it shipped after the pull request opened, say so instead, because it had no chance to run.

For `propose` and `check-failed`, read the links in `escapes`. Then propose the first of these that would have caught them:

1. An automated check: a linter rule, a test, or a CI step.
2. A line in the `diff-review` skill. Word it generically, because that repo is public.
3. A line in the affected repo's `CODING_STANDARDS.md` or `AGENTS.md`.

Present the proposal with its evidence, and wait. Change nothing until the user agrees.

Record the answer as soon as it comes, so that no other session asks again:

```
~/.claude/skills/log-escape/scripts/escape_log.py check swallowed-failure "diff-review: Swallowed failure"
~/.claude/skills/log-escape/scripts/escape_log.py decline swallowed-failure "too noisy to flag"
```

After a yes, build the check. When it belongs in another repo, open an issue there instead. In a public repo, describe the mistake generically, and leave out private repo names, links, and summaries. When you can do neither, tell the user that the check is recorded but not built.

A declined pattern stays quiet until it has recurred enough to be proposed again.

When an agreed check is dropped before it ships, record a `decline` with `--drop-check`. If it had replaced an older check that still runs, record that older one with `check` first, and then a plain `decline`. The older text is in `git -C ~/ProjectRepos/review-log log -p origin/main -- patterns.md`.

This step is done when every proposal is in front of the user, or has a recorded answer with its check built or filed.
