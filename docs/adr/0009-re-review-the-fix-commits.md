# Re-Review the Fix Commits

> **Extended by [ADR 0011](0011-baselines-on-the-fix-commits.md)** — the re-review also runs `/diff-review`'s miss baseline and its Accuracy and Conflicting instructions concerns on the fix range.

> **Update:** this repo now has the escaped-defect log, as the [`log-escape` skill](../../claude/skills/log-escape/SKILL.md). The text below says that it was not ported.

`/implement` reviews a change twice before its pull request opens, with `/diff-review` and then `/code-review high`. It now also re-reviews only the commits that fixed those reviews' findings, in a fresh subagent. When that range has a write path, the re-review also runs `/diff-review`'s Multi-user axis on it. We did not run `/code-review` a second time over the whole branch. The bugs that got through sat in the fix commits, and the same reviewer over the same diff would likely repeat the same blind spots.

## Consequences & Tradeoffs

The evidence comes from the work dotfiles, where the same skills run on a team repo. In three months of that repo's pull requests, human reviewers found eight high-severity bugs, and four were visible in the diff alone. Three of those four sat in commits that fixed an earlier review finding, and no reviewer saw those commits again before the pull request opened. Races were the most common escape, and three of five entered after the pre-PR review ran. The Multi-user axis, rerun unchanged on the fix range, flagged all three.

The same investigation changed `/diff-review` in two ways, which this repo adopts too. A race stays ⚪ Keep only when a comment or a documented standard records the outcome as a choice, such as last-write-wins. The Multi-user axis also treats a background job as a second actor, because one escape was a job racing a person's save.

A whole-branch second pass was rejected because it spends a full review on a small diff. A full `/diff-review` over the fix range was rejected because it reruns five axes that fixes rarely need again. The re-review loops until a pass comes back clean, capped at two passes, so a fix that keeps producing findings goes to the user instead of spinning. The subagent costs tokens on every pull request whose reviews led to a fix, and that cost was accepted.

The work side also logs escaped defects, the bugs a person catches after the pre-PR review. That log is not ported here, and [issue #133](https://github.com/zorn/dotfiles/issues/133) tracks whether to add one.

This follows [zorn-rxv/dotfiles ADR 0006](https://github.com/zorn-rxv/dotfiles/blob/main/docs/adr/0006-re-review-the-fix-commits.md) and [ADR 0007](https://github.com/zorn-rxv/dotfiles/blob/main/docs/adr/0007-races-in-the-fix-re-review.md), which settled the same rule in two steps.
