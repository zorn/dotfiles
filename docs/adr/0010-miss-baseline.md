# Miss Baseline

`/diff-review`'s Standards axis gains a miss baseline: a short, named list of mistakes that kept reaching a pull request after its local review. This narrows [ADR 0002](0002-no-correctness-axis.md) again, as [ADR 0007](0007-multi-user-review-axis.md) did for races. An incomplete condition, a narrow pattern, and a swallowed failure are now checked here, and general correctness stays with `/code-review`. The entries come from the review log that [issue #133](https://github.com/zorn/dotfiles/issues/133) set up, where each one recurred in at least four pull requests.

## Consequences & Tradeoffs

The overlap with `/code-review` is accepted for the reason ADR 0007 gives: this is a named list, not a second open-ended bug hunt, so the two reviews should not drift into duplicates. The list grows only when the log shows a mistake recurring, so it does not become the correctness axis that ADR 0002 rejected. When a listed mistake still escapes, the log reports that its check failed, and the entry is reworded or replaced.

Two optional `shellcheck` rules, `check-extra-masked-returns` and `check-set-e-suppressed`, were tried first for swallowed failures. On the original scripts from [#126](https://github.com/zorn/dotfiles/pull/126) and [#128](https://github.com/zorn/dotfiles/pull/128), they flagged two of the four cases. They would also add 62 warnings to this repo's non-test scripts.
