---
name: implement-spec
description: Build every ticket of a spec in parallel worktrees, merged onto one integration branch and delivered as a single pull request.
argument-hint: "Spec issue number"
license: MIT
disable-model-invocation: true
metadata:
  forked-from: https://github.com/mattpocock/skills
  forked-skill: implement-spec
  forked-on: "2026-12-27"
  upstream-copyright: Copyright (c) 2026 Matt Pocock, MIT
  editor: Mike Zornek
---

You are the orchestrator. The argument is a spec issue whose tickets `/to-tickets` published. Deliver the whole spec on one **integration branch**, as one pull request.

The tickets are a **task graph**, not a list of steps. The **frontier** is every unbuilt ticket whose blockers are all **landed**. A ticket is landed when its merge commit is on the integration branch and the suite passes there. Ignore the issues' open or closed state for this spec's own tickets, because they stay open until the pull request merges. A blocker outside the spec counts as landed when its issue is closed as completed.

Subagents do the hands-on work of building tickets, debugging included, each with a fresh context. Talk to them in **context pointers**: issue numbers, paths, and commits, not copies of what those hold.

## 1. Stand on the integration branch

The integration branch is the spec issue's own `zorn/issue-<spec>-<slug>`, in its own linked worktree. The global Worktrees rule says how to detect one. In the primary checkout, or on a branch that names another issue, stop and hand over this command, with the repo's default branch filled in:

```
git fetch && wt herdr zorn/issue-<spec>-<slug> --base origin/<default>
```

Then check the branch's pull request, as step 2 of `~/.claude/skills/implement/SKILL.md` does. When it has merged or closed, stop as that step says. When it is open, the build is over: go to step 5 below, and enter `/implement`'s steps where its step 2 sends you.

The tree must be clean. When `.config/wt.toml` calls `hooks/postgres`, run `~/.claude/hooks/post-start-status.sh --wait` with a Bash timeout of 600000 ms, then `mix ecto.migrations`. If either fails, stop and ask the user to fix the database. Every ticket worktree would fail the same way, in a background step.

## 2. Read the task graph

Read the spec's body with `gh issue view <n>`, and its comments with `gh issue view <n> --comments`. Outside a terminal, `--comments` leaves the body out.

Find its tickets by the **Parent** section that `/to-tickets` writes, which holds a `#<spec>` reference or a URL:

```
gh api --paginate 'repos/{owner}/{repo}/issues?state=all&per_page=100' --jq '.[] | select(.pull_request == null) | select((.body // "") | test("## Parent[^#]*(#|/issues/)<spec>\\b")) | {number, title, state, state_reason}'
```

Read each ticket's body and comments the same way as the spec's. Read its blockers from GitHub:

```
gh api --paginate 'repos/{owner}/{repo}/issues/<ticket>/dependencies/blocked_by' --jq '.[] | {number, state, state_reason}'
```

Stop and tell the user when there are no tickets, when a ticket's **Blocked by** section disagrees with GitHub, or when the edges form a cycle. Leave out a ticket that is already closed, and say so in step 3. If another ticket depends on one closed as not planned, ask what that means for the dependent.

**Find what an earlier run finished.** Git holds the state. A landed ticket has a merge commit titled `Merge ticket #<n>`:

```
git log --first-parent --merges --format='%h %s' origin/<default>..HEAD
```

Do not infer it from the branch being an ancestor of the integration branch. A new ticket branch with no commits passes that test too, and its ticket would be skipped unbuilt. Three other states can turn up:

- **The newest merge commit may not have passed the suite,** because the run can end between the two. Run the suite now, and treat a failure as step 4 does.
- **A ticket's branch exists but the ticket has not landed,** or the branch has commits past its merge. The ticket is unbuilt. Its implementer continues on that branch, so tell it to read `git log` and `git status` first.
- **A ticket's branch has its own pull request, or does not contain the integration branch's starting commit.** That work belongs to `/implement` or `/dispatch`. Stop and ask.

## 3. Confirm the plan once

`tdd` allows no test at an unconfirmed seam, and a background subagent cannot ask. So settle every ticket's seams with the user now. Explore the code enough to name them. When the tickets need heavy research, have one subagent write notes to a directory outside the repo, and point the implementers at the files.

Show one row per ticket: its number and title, its blockers, its branch, its state (unbuilt, continued, landed, or left out), and its proposed seams. Name a seam that a blocker will create by the behavior it exposes. Give each ticket branch the name `zorn/issue-<ticket>-<slug>`, so `/dispatch` sees that the ticket is taken.

When the combined pull request looks too large to review well, say so above the table, and suggest where to split the spec.

Wait for "go". Nothing is created before it.

## 4. Build the frontier

Keep at most three implementers running. Whenever a slot is free and the frontier is not empty, start the next ticket.

**Create the worktree** with `wt`, never with the Agent tool's `isolation`, because `wt`'s hooks give the worktree its port and databases. Run it from the integration worktree, just before the implementer starts, so the branch begins at the current tip:

```
wt switch --create <ticket branch> --base <integration branch> --no-cd --format=json
```

The JSON on stdout holds the worktree's `path`. For a branch that already exists, leave out `--create` and `--base`. If `wt` asks to approve the repo's hooks, stop and have the user approve them.

**Start a fresh background subagent** with this brief, filled in:

> Build ticket #`<ticket>` of spec #`<spec>`. Read both with `gh issue view <n>` and `gh issue view <n> --comments`; you need both calls, because `--comments` leaves the body out.
>
> Your worktree is `<path>`, on branch `<ticket branch>`. Your shell may start each command in another directory, so begin every Bash command with `cd <path> &&`, and use absolute paths under it in every other tool. Another directory is another agent's branch and databases.
>
> `<When .config/wt.toml calls hooks/postgres:>` Before anything uses the databases, run `~/.claude/hooks/post-start-status.sh --wait` there with a Bash timeout of 600000 ms. If it fails, stop and report it.
>
> Call the Skill tool with `tdd` and build the ticket. The user has already confirmed these seams, so do not ask again: `<seams>`. If one turns out to be wrong, stop and report that. Do not choose another.
>
> Commit as you go. When the ticket is built, merge `<integration branch>` into your branch, resolve any conflict, and run the project's typecheck and full test suite. Do not push, open a pull request, or edit an issue.
>
> Report in a few lines: `done` with your `HEAD` SHA, or `stuck` with what you need. Add only what a later ticket must know and cannot read from the commits.

**Land each ticket as its implementer reports `done`,** one at a time. Check that the ticket worktree's tree is clean and that its branch has commits of its own. Then, in the integration worktree, note whether the ticket branch contains the current tip (`git merge-base --is-ancestor HEAD <ticket branch>`), and merge:

```
git merge --no-ff -m "Merge ticket #<n>: <title>" <ticket branch>
```

Pass `--no-ff` always. The ticket branch contains the integration tip, so git would otherwise fast-forward and leave no merge commit to mark the ticket landed.

- **Clean, and the branch contained the tip:** the merged tree is the one the implementer tested. The ticket has landed.
- **Clean, but the tip had moved:** nobody has tested this combination. Run the full suite in the integration worktree. The ticket lands when it passes.
- **A conflict, or a failing suite:** run `git merge --abort` if the merge is unfinished. Start a fresh **merger subagent** in the ticket's worktree. Point it at both tickets and give it the implementer's worktree and database instructions. It merges the integration branch into the ticket branch, fixes the conflict or failure, passes the full suite, and commits. Land nothing else until it reports, so the tip stands still. Then merge the ticket branch again.

A landed ticket can open new frontier, so refill the free slots.

**A stuck ticket pauses only the tickets it blocks,** directly or through others. Keep building the rest. A merger that cannot finish makes its ticket stuck too. If the failing merge is already on the integration branch, land nothing more and start nothing new, because every new worktree would inherit the failure.

The build is done when every ticket has landed. If tickets are stuck and nothing else can run, stop before review and report each one: what it needs, and which tickets wait on it. Once the user answers, continue the ticket on its existing branch, and return to this step.

## 5. Review, open the pull request, and clean up

Read `~/.claude/skills/implement/SKILL.md` and follow its steps 4 to 7 on the integration branch, with the user settling the review findings as they say. The build is already committed. Three things differ, because this branch holds a spec:

- **In its step 4,** give `diff-review` the spec and every ticket number, so its Spec axis checks all of them.
- **In its step 5,** give `pull-request` the same numbers. The body closes the spec and every ticket the branch built, with the keyword repeated for each (`Closes #10, closes #12`).
- **After its step 5 has pushed the branch,** remove the ticket worktrees, before its step 6. GitHub then holds every commit, and the worktrees do not sit through the wait for review.

To remove them, run `git fetch`, then take each ticket branch in turn, from the integration worktree:

1. Confirm that its work is in the pushed branch: `git merge-base --is-ancestor <ticket branch> origin/<integration branch>`.
2. Confirm that its tree is clean: `git -C <path> status --porcelain` prints nothing.
3. Run `wt remove --foreground -D <ticket branch>`. `wt` compares against the default branch, so it would keep the local branch without `-D`. The first check is what makes `-D` safe.

When a check fails, or `wt` refuses, leave that worktree and report the reason. Never pass `-f`. Include any worktree left behind in the final report.
