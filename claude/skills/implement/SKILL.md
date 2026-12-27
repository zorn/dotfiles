---
name: implement
description: Build an issue end to end — branch, TDD, review, PR, and the Copilot feedback loop.
argument-hint: "Issue number, or a spec/ticket path"
license: MIT
disable-model-invocation: true
metadata:
  forked-from: https://github.com/mattpocock/skills
  forked-skill: implement
  forked-on: "2026-08-03"
  upstream-copyright: Copyright (c) 2026 Matt Pocock, MIT
  editor: Mike Zornek
  note: substantially rewritten — upstream was five lines with no branch, PR, or review-response steps
---

Take a piece of work from an issue to a pull request with its review threads answered. The steps are ordered and each has a bar to clear; do not run ahead of them.

## 1. Read the work

The argument is an issue number, or a path to a spec or ticket. For an issue, read the body with `gh issue view <n>`, **and every comment** with `gh issue view <n> --comments`. Run both: outside a terminal, `--comments` prints the comments without the body. Decisions get made in comment threads, and a body-only read misses them.

If the work is not settled enough to build, stop and say so. `/grill` settles it; `/to-tickets` splits it when it is settled but too big for one branch. Neither is something to push through.

## 2. Branch

In a linked worktree, the global Worktrees rule governs this step. Check the branch's PR first:

- **The PR has merged or closed:** stop, and hand over `wt herdr` as that rule says.
- **The branch names a different issue from the one you were given:** stop and hand over `wt herdr` the same way. Each issue gets its own worktree.
- **No PR yet:** work on the current branch, and skip the commands below.
- **The PR for this issue is still open:** work on the current branch. When the tree is clean and `HEAD` equals the PR's head commit (`gh pr view --json headRefOid`), the build is done and the worktree is back for review, so go straight to step 6. When the local work only fixes review comments on the PR, committed or not, follow step 6 as written, and count that work as its fixes. Otherwise local work has not reached the PR yet, so continue from step 3, and it goes through review and push like any other round.

In the primary checkout, branch off updated `main`:

```
git checkout main && git pull --ff-only
git checkout -b zorn/issue-<NNN>-<short-slug>
```

The `zorn/issue-<NNN>-` prefix is required — it is what ties the branch back to its issue, both for `diff-review`'s spec axis and for anyone reading a branch list. The slug is a few kebab-case words, not the whole title.

Work with no issue behind it gets `zorn/<short-slug>`, and is the exception rather than the shape to aim for.

## 3. Build with TDD

Hand off to `tdd` and stay inside its loop. Its rules bind here: seams confirmed with the user before any test is written, one vertical slice at a time, red before green.

Run the project's typecheck and the test file under change as you go; run the full suite once before moving on.

## 4. Review before the PR exists

Before you commit the build, and again before you commit each round of fixes, search the repo for every other place that states what you changed: the old name, value, wording, or rule. Read the whole passage around each match, and correct each one that the change makes false.

Run the repo's formatter, then commit the build, and check that `git status` is clean. The reviews read both the commits and the files around them, and formatting first leaves the check below nothing to rewrite while they read.

Note the branch's `HEAD` SHA as the **review point**. Every later commit in this step is a fix, and the re-review below covers them as one range.

Then start the **check gate** beside the first review. The gate is the repo's own check command, such as `mix precommit`, passing on the commit you are about to push. A pass counts only for the commit it ran on, so run it again after any later commit:

- **Run the command exactly as the repo defines it,** with `run_in_background`. A retyped or split copy can drift from what CI runs, and a pipe to `tail` hides a failure. When the repo has no such command, run the checks its CI workflows run.
- **Do not edit files while it runs.** A formatter in it can overwrite the edit.
- **When it rewrites files, commit them and run it again.**
- **When it fails, find the cause first.** Fix and commit what this branch broke, and run it again. When the cause is elsewhere, such as a stopped database or a failure that `main` has too, stop and tell the user.

Run `git fetch origin main`, then run `diff-review` against `origin/main`. A worktree's local `main` goes stale, and a stale base puts other pull requests' commits in the diff. Reviewing here rather than after pushing is the whole point of the ordering — the diff is still cheap to change.

Commit nothing until the review has returned too, so that every axis reads the same code. Then settle the check run before you apply the review's findings. Commit each review's fixes before the next review runs.

Apply what it recommends. Findings arrive as a numbered decision list, and that skill's contract governs how the user's reply is read.

Once those changes are applied, run `code-review` yourself through the Skill tool. It hunts correctness bugs, which `diff-review` targets only for races between two people, or a person and a background job, and for the few mistakes in its miss baseline. Running it here means its fixes land before Copilot and the reviewer see the diff. It runs after the `diff-review` changes so that it reviews the code that will ship, those changes included.

Pass `high origin/main...HEAD`: `high` is the effort level, and the range is the target. Never pass a bare branch name: `high main` reviews main's own code and never sees this branch. Never pass `max` or `ultra` unless the user asks: those levels start many reviewer subagents and cost the most. Leave out `--fix` and `--comment`. Present its findings as a decision list, and apply them the same way as `diff-review`'s.

Then re-review the fixes in a fresh subagent. First scan `git diff <review point>..HEAD` for a write path, as `diff-review` step 7 defines one, because the scan decides the subagent's tasks. Start the subagent with the Agent tool, and have it run `code-review` through the Skill tool with `high <review point>..HEAD` as its target and return the findings unchanged. The range holds only the commits made since the build: fixes for both reviews and for the check gate. The subagent matters because it has never seen the conversation that wrote those fixes, so it does not share that conversation's framing. A `code-review` called from this session may run inside it. Code written to fix a review finding gets less scrutiny than the original change, and [ADR 0009](https://github.com/zorn/dotfiles/blob/main/docs/adr/0009-re-review-the-fix-commits.md) records the evidence and why this beats a second whole-branch review. Settle its findings the same way as before.

Give the same subagent a second task every time: apply three of `diff-review`'s checks to the range. Two are concerns of the prose baseline, in step 4 of `~/.claude/skills/diff-review/SKILL.md`: Accuracy and Conflicting instructions. The third is the miss baseline, in step 3. The subagent reads them there. It follows part (c) of the Standards brief and parts (d) and (e) of the Prose brief in step 8, in each brief's output format, with `git diff <review point>..HEAD` as the diff and `git log <review point>..HEAD --oneline` as the commit list. It does not invoke the `diff-review` skill, which would run every axis. It returns the findings unchanged, under a Standards heading and a Prose heading. Each heading holds finding lines, `No findings.`, or `Failed: <reason>`. A reply with anything else has failed, and the failure rule at the end of this step covers it. Present the findings as `diff-review` step 9 does, and settle them like the others. The first `diff-review` ran before these commits existed, so without this task nothing checks them against the list of mistakes that keep recurring. [ADR 0011](https://github.com/zorn/dotfiles/blob/main/docs/adr/0011-baselines-on-the-fix-commits.md) records the evidence.

When the scan finds a write path, give the same subagent a third task: apply `diff-review`'s Multi-user axis to the range. It reads `~/.claude/skills/diff-review/reference/multi-user-baseline.md` and the Multi-user brief in step 8 of `~/.claude/skills/diff-review/SKILL.md`. It follows that brief with `git diff <review point>..HEAD` as the diff and `git log <review point>..HEAD --oneline` as the commit list. It does not invoke the `diff-review` skill, which would run all six axes. It returns those findings unchanged under their own heading. Present them as `diff-review` step 9 does, including its rule for keeping a race, and settle them like the others. Change nothing until every task of the round has returned a valid reply, retries included. A fix committed earlier would move `HEAD`, and the later tasks would read a range that the scan did not. Each later re-review repeats the scan, and every task, on its own range. A fix often adds a lock or a guard to one path, and races enter there after the pre-PR review has run.

If the re-review led to new fixes, re-review again, from the previous re-review's `HEAD` to the new `HEAD`. Stop after two re-reviews. If the second one still finds something, apply what is settled, tell the user that the cap was reached, and go on to step 5. The fixes for that last pass have had no review, and fixes that keep producing findings need a person's look. Name their commits for the PR body, so the reviewer knows where to look closest. Skip the re-review entirely when the range is empty or holds only formatter output.

Move to step 5 only after the last review's findings are settled and the check gate has passed on the final commit. When the gate needed a fix that no review has read, re-review those fixes as one range once the gate passes. If the cap is already reached, treat them like the fixes of that last pass. Nothing is pushed before this point, so that no reviewer and no Copilot pass sees code that these reviews have not. The only exceptions are the last fixes after the re-review cap, and a review that the user waives.

**The failure rule** covers every review in this step: `diff-review` and each of its axes, `code-review`, and each task of a re-review. A review has failed when it cannot run, or when it returns anything other than findings or a statement that there are none. Run it once more. After a second failure, stop and tell the user which review did not happen. Go on without it only when the user waives it. `diff-review` runs a failed axis again by itself, so read its footer even when it returns findings: an axis marked `failed, not reviewed` has already failed twice. Do not run it again. Stop for that axis as above.

Then list the pages the change touches, so the user can check them by hand without asking. Give each one as a full URL on this worktree's dev server port, with the role to sign in as and what to look for. When the change shows on no page, say so in one line.

## 5. Push and open the PR

Push the branch, then hand off to `pull-request`. It owns the body and the opening — the story, the flavor, the reviewer's evidence, and the checks that run before `gh pr create`. Pass it the issue number so it can read the work behind the change.

Four things it needs from here that it cannot see on its own: open a real PR rather than a draft; when step 4 reached the re-review cap, list the unreviewed fix commits under `Worth a reviewer's attention`; list there too any review that the user waived under step 4's failure rule; and carry over the findings from step 4 that you declined and a reviewer might reasonably overturn — a trade-off you picked a side on, a risk you are accepting, a deviation from the issue. Leave out false positives, nits, and out-of-scope suggestions; the PR body is for a reviewer who has not seen the work, not a log of the review.

## 6. Work the Copilot feedback

Opening the PR triggers an automatic Copilot review. Watch for it — **as a `Monitor` command, never as a blocking foreground call**:

```
Monitor(
  description: "PR feedback and checks on #<pr-number>",
  command: "WATCH_SETTLE=1 ~/.claude/skills/implement/scripts/watch-pr-feedback.sh <pr-number>",
  timeout_ms: 1800000,
)
```

The script polls until told to stop, so running it in the foreground buys nothing and burns the whole tool timeout while showing you nothing. `Monitor` turns each new item into a notification that arrives while you keep working; `WATCH_SETTLE=1` lets the watch end itself once checks are done and the review has landed, rather than sitting armed until timeout. When no review arrives within 10 minutes, the watch settles anyway and says `no review arrived`, so a PR that gets no review does not read as silence. Keep the 30-minute `timeout_ms`: `Monitor`'s 5-minute default ends the watch before the 10-minute review wait is over. After a `no review arrived` settle, say in the step 7 report that no review came, so a late review gets a second look.

It emits one line per new inline review comment, review summary, or PR comment, and one per check that fails or is canceled — so a crashed job does not read as silence. It remembers what it has already reported in a state file, `${TMPDIR:-/tmp}/pr-feedback-seen-<owner>-<repo>-<pr-number>.txt`, so nothing is announced twice. That file outlives the session and the worktree. When the PR predates this session, delete the file before you start the watcher, so it reports every comment again. Skip a thread whose newest comment is your own reply, and answer any comment that came after it. Progress goes to stderr, so `Read` the monitor's output file to see elapsed time and the check rollup without waiting for an event.

**Evaluate every comment before acting on it. Copilot is a reviewer, not an authority** — it does not know this repo's conventions and has been confidently wrong about them. Declining a comment is a legitimate outcome; ignoring one is not.

Then run steps 1 and 2 of `log-escape` on every comment you confirmed as a real problem. They decide which ones the step 4 reviews could have caught, and log those. Do this before you reply, because a resumed session skips a thread that already has your reply. When logging fails, reply anyway. Put the error and the `add` command for each unlogged escape in the step 7 report, so that they can be logged later.

When you made fixes, commit them, and push once the step 4 check gate passes. Neither these fixes nor any that the gate needs here go back through the step 4 reviews. Then reply in each thread, including the ones you declined:

```
gh api repos/<owner>/<repo>/pulls/<pr>/comments/<comment-id>/replies -f body="$(cat reply.md)"
```

Write the body to a file and pass it with `$(cat …)` — an inline body loses backticks in fish, silently.

A reply is a sentence or two saying what you did or why you did not. "Fixed in `<sha>`" is complete; so is a declined finding with its reason. An unanswered thread reads as one you missed.

Once every thread has a reply, run `~/.claude/skills/log-escape/scripts/escape_log.py patterns --repo <owner/name>`, and act on each `propose` or `check-failed` as step 3 of `log-escape` says. Read the verdicts again here, because another session may have settled one, or an earlier session may have ended before it asked.

## 7. Done

The work is done when every review thread has a reply, the escapes are logged or their error is reported, checks are green, and the branch is pushed.

Report which comments you applied, which you declined, and which you logged as escapes. Include any check that `log-escape` proposes. A summary listing only the fixes hides the judgment calls, and those are the ones worth the user's attention.

Say what the change needs beyond merging — a re-link, a reload, a restart, or a doc that now describes it wrongly — or that it needs nothing. The user should not have to ask.

End the report with the **loose ends**, so that the user can close the session without asking what is left:

- **Memories:** save what is worth keeping, under the memory rules you already have, and name each one you saved.
- **Work noticed but not done:** go back over the session for declined findings that still matter, cases nobody checked, and problems outside the issue's scope. Number each one, and give it a proposed issue title and a one-line reason. Create only the issues the user picks.

When there are none, say so in one line. When the user says that the PR has merged, confirm it with `gh pr view --json state`, then repeat this for whatever is new since the report.

Merging is the user's call. Do not merge.
