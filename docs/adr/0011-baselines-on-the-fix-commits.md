# Baselines on the Fix Commits

`/implement`'s re-review of the fix commits now also applies three of `/diff-review`'s checks to that range: the miss baseline from [ADR 0010](0010-miss-baseline.md), and the Prose axis's Accuracy and Conflicting instructions concerns. This extends [ADR 0009](0009-re-review-the-fix-commits.md), where the re-review ran only `/code-review`, plus the Multi-user axis when the range had a write path. `/diff-review` runs before the fixes exist, so a recurring mistake that a fix introduced was never checked against the list that names it.

## Consequences & Tradeoffs

The evidence is [#167](https://github.com/zorn/dotfiles/pull/167). Copilot found ten real problems there after the local reviews, and all ten sat in text that a fix commit wrote. Five matched patterns that already had a check in `/diff-review`: two incomplete conditions, a narrow pattern, a false statement, and a pair of conflicting instructions. Four of those five were in a range that a re-review covered. The narrow pattern was in the last fix commit, which the cap of two re-reviews leaves unreviewed, so this change would not have reached it.

ADR 0009 rejected a full `/diff-review` over the fix range, and that still holds. Apart from the Multi-user axis, which ADR 0009 already runs when the range has a write path, the rest of `/diff-review` stays out until the review log shows one of its patterns escaping from a fix commit. The added cost is one more task for a subagent that already runs.
