# Baselines on the Fix Commits

`/implement`'s re-review of the fix commits now also applies two of `/diff-review`'s checks to that range: the miss baseline from [ADR 0010](0010-miss-baseline.md) and the Prose axis's Accuracy concern. This extends [ADR 0009](0009-re-review-the-fix-commits.md), where the re-review ran only `/code-review`, plus the Multi-user axis when the range had a write path. `/diff-review` runs before the fixes exist, so a recurring mistake that a fix introduced was never checked against the list that names it.

## Consequences & Tradeoffs

The evidence is [#167](https://github.com/zorn/dotfiles/pull/167). Copilot found ten real problems there after four local reviews, and all ten sat in text that a fix commit wrote. Four matched patterns that already had a check in `/diff-review`. Three of those four were in the range that a re-review covered. The fourth was in the last fix commit, which the cap of two re-reviews leaves unreviewed, so this change would not have reached it.

ADR 0009 rejected a full `/diff-review` over the fix range, and that still holds. These two checks are the ones whose patterns the review log shows escaping. The other checks stay out until the log shows the same for them. The added cost is one more task for a subagent that already runs.
