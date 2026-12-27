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

The tickets are a **task graph**, not a list of steps. A ticket has **landed** when its merge commit is on the integration branch and its own branch, if it still exists, holds no commits past that merge. The **plan** is the set of tickets the user confirms in step 3 for this run to build. The **frontier** is every ticket in the plan that has not landed, that this run has not yet given to an implementer, and whose blockers have all landed. This spec's issues stay open until the pull request merges, so an open issue says nothing about whether its ticket has landed. Three kinds of blocker count as landed without a merge commit: an issue outside the spec that is closed as completed, a ticket of this spec that step 3 confirms was delivered earlier, and a blocker that the user waives in step 3.

Subagents do the hands-on work of building tickets, debugging included, each with a fresh context. Talk to them in **context pointers**: issue numbers, paths, and commits, not copies of what those hold.

In every step, a `gh`, `git`, or `wt` command that exits nonzero has failed. Never read its missing output as "none found". Stop and report it, unless the step says what to do. Quote every branch name and path in a command, because git allows shell characters in a branch name and a path can hold spaces.

## 1. Stand on the integration branch

The integration branch is the spec issue's own `zorn/issue-<spec>-<slug>`, in its own linked worktree. The global Worktrees rule says how to detect one. Anywhere else, including a linked worktree whose branch names another issue or none, stop and hand over the command that gets there. Run `git fetch --prune`, then look for the branch by its prefix with `git worktree list` and `git branch --all --list 'zorn/issue-<spec>-*' 'origin/zorn/issue-<spec>-*'`:

- **Its worktree exists:** give the user the path.
- **Only the branch exists:** `git fetch && wt herdr-resume <branch>`.
- **Neither exists:** `git fetch && wt herdr zorn/issue-<spec>-<slug> --base origin/<default>`, with the repo's default branch filled in.

On the integration branch, the tree must be clean. If it is not, stop and ask the user what to do with the changes. When `.config/wt.toml` calls `hooks/postgres`, run `~/.claude/hooks/post-start-status.sh --wait` with a Bash timeout of 600000 ms, because the setup of a new worktree runs in the background and nothing may change the checkout under it. If it fails, stop and report it. Run `git fetch --prune`, then check the branch's pull request with `gh pr list --head <branch> --state all --json number,state,headRefOid`. An open one decides. A merged or closed one can belong to an earlier branch of the same name, so run `git fetch origin refs/pull/<number>/head`, and count it only when `HEAD` is its `headRefOid` or an ancestor of it. When it is neither, ask the user whether this branch is new work.

- **Merged:** an earlier run may have ended before its cleanup. Do step 6 below, with one change: the remote branch may be gone, so compare against the pull request's `headRefOid` instead of `origin/<integration branch>`. Then stop, as the global Worktrees rule says.
- **Closed:** stop, as the global Worktrees rule says, and list any ticket worktrees that remain.
- **Open, or none:** **sync** first. When `origin/<branch>` exists and `git merge-base --is-ancestor origin/<branch> HEAD` exits 1, run `git merge origin/<branch>`. This checkout then holds every commit that was pushed from elsewhere. If it conflicts, abort it and stop. If it merged anything, refresh, as defined below, and run the typecheck and full suite. Stop and report a failure.

After the sync, an open pull request means that the build is over. When `HEAD` equals the pull request's head commit, do step 6 below, then read `~/.claude/skills/implement/SKILL.md` and follow it from its step 6. Otherwise local work has not reached the pull request, so go to step 5 below. With no pull request, carry on here.

When `.config/wt.toml` calls `hooks/postgres`, run `mix ecto.migrations`. If it fails, stop and ask the user to fix the database, because every ticket worktree would fail the same way.

**Refresh** a worktree after every merge into it: update its dependencies and migrate its databases, the way the project does after a pull. `wt`'s hooks do that only when they create the worktree, so another ticket's new package or migration would otherwise look like a failing test. If a migration fails, run it once more. Another agent's migration can collide with it on something the whole server shares, such as a role.

## 2. Read the task graph

Read the spec's body with `gh issue view <n>`, and its comments with `gh issue view <n> --comments`. Outside a terminal, `--comments` leaves the body out.

Find its tickets by the **Parent** section that `/to-tickets` writes:

```
gh api --paginate 'repos/{owner}/{repo}/issues?state=all&per_page=100' --jq '.[] | select(.pull_request == null) | . + {parent: ((.body // "") | split("## Parent")[1] // "" | split("\n## ")[0] // "")} | select(.parent | test("(#|/issues/)<spec>\\b")) | {number, title, state, state_reason, parent}'
```

Read each `parent`, and drop a row that names another repo's issue, or that mentions the spec without being its ticket.

Read each ticket's body and comments the same way as the spec's. Read its blockers from GitHub, and compare `url` before you match a blocker to a ticket, because another repo can use the same number:

```
gh api --paginate 'repos/{owner}/{repo}/issues/<ticket>/dependencies/blocked_by' --jq '.[] | {number, state, state_reason, url: .html_url}'
```

Stop and tell the user when there are no tickets, when a ticket's **Blocked by** section disagrees with GitHub, or when the edges form a cycle.

**Find what already exists.** Git holds the state of an interrupted run. A landed ticket has a merge commit titled `Merge ticket #<n>`:

```
git log --merges --format='%h %s' origin/<default>..HEAD
```

Do not infer it from the ticket branch being an ancestor of the integration branch. A new ticket branch with no commits passes that test too, and its ticket would be skipped unbuilt.

For each ticket, look for an earlier branch by its prefix, whatever its slug: `git branch --all --list 'zorn/issue-<ticket>-*' 'origin/zorn/issue-<ticket>-*'`.

This step is done when every ticket has its blockers and one state, the first that matches:

1. **landed:** it has landed, as defined above.
2. **closed:** its issue is closed.
3. **started:** it has a branch, here or on origin.
4. **unbuilt:** none of the above.

Do not work out whose branch a started ticket has. This skill, `/implement`, and the user all leave the same traces. Collect the evidence for step 3 instead:

- its commits that are not on the integration branch, and whether the local branch and origin differ
- its pull requests, from `gh pr list --head <branch> --state all`
- where it is checked out, from `git worktree list`
- any agent on it: for a linked worktree, the `agents` field from `~/.claude/skills/dispatch/scripts/worktree-status.sh <branch>`, which matches by Herdr workspace and by directory. The script skips the primary checkout and removed worktrees, so also look in `herdr agent list` for an agent named `issue-<ticket>`

## 3. Confirm the plan once

`tdd` allows no test at an unconfirmed seam, and a background subagent cannot ask. So settle every ticket's seams with the user now. Explore the code enough to name them. When the tickets need heavy research, have one subagent write notes to a directory outside the repo, and point the implementers at the files.

First check the base. An outside blocker can be closed while its code is only on the default branch. Run `git fetch`, and when `git merge-base --is-ancestor origin/<default> HEAD` exits 1, plan to merge `origin/<default>` into the integration branch after "go", and say so.

Show one row per ticket: its number and title, its blockers, its branch, its state, and its proposed seams. When a blocker will create the seam, name it by the behavior it will expose. Name each new branch `zorn/issue-<ticket>-<slug>`, so `/dispatch` sees that the ticket is taken. A started ticket keeps its branch.

Below the table, ask about anything that decides whether a ticket is in the plan:

- **A closed ticket:** was its work delivered, and is it in the integration branch? If so, it counts as landed. If not, it leaves the plan. Does the user waive it as a blocker, or do the tickets it blocks leave too?
- **A started ticket:** show its evidence, and ask whether to continue it here or leave it out. Offer to continue only when it has a local branch that holds every commit origin has, it is not checked out in the primary checkout, no agent is on it, it has no open pull request, and its name holds only letters, digits, and `._/@+-`. Otherwise say what stands in the way. A ticket left out leaves the plan, along with every ticket it blocks, unless the user waives it. Never touch its branch, and never suggest deleting it.
- **A blocker outside the spec that is not closed as completed:** the tickets behind it leave the plan, unless the user waives it.

Say so above the table when the spec does not fit this skill:

- **The combined pull request looks too large to review well.** Suggest where to split the spec.
- **It holds a wide refactor whose batches cannot pass the suite alone.** `/to-tickets` allows those, but every ticket here must pass the suite before it lands. Suggest merging those batches into one ticket.

Wait for "go". Create no branch or worktree before it. The plan is then every ticket the user kept. Merge the default branch now if you said you would. Then refresh, and run the typecheck and full suite. Do both even when nothing was merged, because an earlier run may have stopped before its refresh or on a failure here. If the merge conflicts or the suite fails, stop and report it.

## 4. Build the frontier

Keep at most three implementers running. Whenever a slot is free and the frontier is not empty, start the next ticket.

**Create the worktrees one at a time,** with `wt` and never with the Agent tool's `isolation`, because `wt`'s hooks give each worktree its port and databases. Run it from the integration worktree, just before the implementer starts, so the branch begins at the current tip:

```
wt switch --create <ticket branch> --base <integration branch> --no-cd --format=json
```

For a started ticket, leave out `--create` and `--base`. The JSON on stdout holds the worktree's `path`, and `wt` prints it even when a hook fails, so check the exit status too. If `wt` asks to approve the repo's hooks, stop and have the user approve them.

When `.config/wt.toml` calls `hooks/postgres`, wait for the databases before you create the next worktree: `cd <path> && ~/.claude/hooks/post-start-status.sh --wait`, with a Bash timeout of 600000 ms. Two setups at once can fail, because a migration that creates a Postgres role changes the whole server, not one database. If setup fails, stop and report it.

**Start a fresh background subagent** with this brief, filled in:

> Build ticket #`<ticket>` of spec #`<spec>`. Read both with `gh issue view <n>` and `gh issue view <n> --comments`; you need both calls, because `--comments` leaves the body out.
>
> Your worktree is `<path>`, on branch `<ticket branch>`, and it is ready to use. Your shell may start each command in another directory, so begin every Bash command with `cd <path> &&`, and use absolute paths under it in every other tool. Another directory is another agent's branch and databases.
>
> `<For a started ticket:>` An earlier agent started this ticket. Read `git log` and `git status` first. Commit any work worth keeping, then merge `<integration branch>` into your branch before you build, because it holds the tickets yours depends on.
>
> Call the Skill tool with `tdd` and build the ticket. The user has already confirmed these seams, so do not ask again: `<seams>`. If one turns out to be wrong, stop and report that. Do not choose another.
>
> Commit as you go. When the ticket is built, merge `<integration branch>` into your branch and resolve any conflict. After any merge, update dependencies and migrate the databases, the way the project does after a pull. If a migration fails, run it once more, because another agent's migration can collide with it on something the whole server shares, such as a role. Then run the project's typecheck and full test suite. Commit everything. If the ticket turns out to need no change, make one empty commit that says why. Do not push, open a pull request, or edit an issue.
>
> Report in a few lines: `done` with your `HEAD` SHA, or `stuck` with what you need. Add only what a later ticket must know and cannot read from the commits.

**Land each ticket as its implementer reports `done`,** one at a time. The integration branch only ever receives a tree that has passed the suite:

1. **Check the work.** `git -C <path> status --porcelain` succeeds and prints nothing, and `git log <integration branch>..<ticket branch>` lists commits. If not, send the implementer back once to finish. If that fails too, the ticket is stuck.
2. **Bring it up to date.** When `git merge-base --is-ancestor <integration branch> <ticket branch>` exits 1, another ticket has landed since the implementer tested. In the ticket's worktree, merge the integration branch into the ticket branch, refresh, then run the typecheck and full suite there. When they pass, check that the tree is still clean. A refresh can rewrite a tracked file, such as a lockfile. Commit that change to the ticket branch, because the suite passed with it.
3. **Hand trouble to a merger.** On a conflict, run `git merge --abort`. On a conflict or a failure, start a fresh **merger subagent** in the ticket's worktree, with the brief's worktree, merge, and commit rules. Name the ticket and every ticket that landed since the branches split. It merges the integration branch, fixes the conflict or failure, passes the typecheck and suite, and commits. Land nothing else until it reports. Then repeat checks 1 and 2 on its work.
4. **Merge,** in the integration worktree:

   ```
   git merge --no-ff -m "Merge ticket #<n>" <ticket branch>
   ```

   Pass `--no-ff` always. The ticket branch contains the integration tip, so git would otherwise fast-forward and leave no merge commit to mark the ticket landed. Keep the ticket's title out of the message, because the shell would run a backtick in it. Then refresh the integration worktree, so the reviews and the user's page checks run against the landed code. If that leaves the tree dirty, stop and report it, because the suite passed without that change.

A landed ticket can open new frontier, so refill the free slots.

**A stuck ticket pauses only the tickets it blocks,** directly or through others. Keep building the rest. A ticket is also stuck when its merger cannot finish, or when its subagent ends without reporting `done` or `stuck`.

The build is done when every ticket in the plan has landed. When nothing is running and the frontier is empty but some of them have not landed, stop before review. Report each stuck ticket with what it needs, and each paused ticket with the blocker it waits on. Once the user answers, continue a stuck ticket on its existing branch, and return to this step.

## 5. Review and open the pull request

Read `~/.claude/skills/implement/SKILL.md` and follow its steps 4 and 5 on the integration branch. The user settles the review findings, as those steps describe. The branch holds a whole spec, so two things differ:

- **In its step 4,** give `diff-review` the spec and every ticket number, so its Spec axis checks all of them.
- **In its step 5,** give `pull-request` the same numbers. The body closes every ticket the branch built, with the keyword repeated for each (`Closes #10, closes #12`). It closes the spec too, unless a ticket left the plan with its work still to do. Then it uses `Refs` for the spec and names that ticket. When the pull request is already open, push to it instead.

Then do step 6 below, and follow `/implement`'s steps 6 and 7.

## 6. Remove the ticket worktrees

Do this once the integration branch is pushed. GitHub then holds every commit, and the worktrees do not sit through the wait for review.

Run `git fetch`. From the integration worktree, find the tickets this branch landed with `git log --merges --format=%s HEAD`, which shows each as `Merge ticket #<n>`. Keep only this spec's tickets, found with step 2's Parent query, because the history can hold an earlier spec's merges. Take only the worktrees of those tickets, by their `zorn/issue-<n>-` prefix in `git worktree list`. Any other ticket worktree belongs to someone else, even when the checks below would pass. For each in turn:

1. Confirm that its work is in the pushed branch: `git merge-base --is-ancestor <ticket branch> origin/<integration branch>` exits 0.
2. Confirm that its tree is clean: `git -C <path> status --porcelain` succeeds and prints nothing.
3. Confirm that no agent is using it: every agent in the `agents` field from `~/.claude/skills/dispatch/scripts/worktree-status.sh <ticket branch>` is `idle` or `done`. Removal closes the worktree's Herdr workspace, and any agent in it.
4. Run `wt remove --foreground --no-delete-branch <ticket branch>`.

The flag keeps the branch, so `/dispatch` still sees that the ticket is taken. Without it, `wt` deletes a branch that adds nothing to the default branch, such as one with only an empty commit. Never pass `-D` or `-f`. When a check fails or `wt` refuses, leave that worktree.

In the final report, name any worktree left behind with its reason. List the branches that passed check 1 too, for the user to delete with `git branch -D` once the pull request merges. List any other ticket branch apart from those, with its commits that are not in the pull request, because deleting it would lose them.
