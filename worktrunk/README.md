# Worktrees with worktrunk

A runbook for running several copies of a Phoenix app side by side, one per git worktree, so parallel coding agents never share a port or a database. [worktrunk](https://worktrunk.dev) (`wt`) creates and removes each worktree, and its hooks ready it and tear it down. [Herdr](https://herdr.dev) is where you work in it. [ADR 0003](../docs/adr/0003-worktrunk-not-herdr-creates.md) and [ADR 0004](../docs/adr/0004-worktree-values-in-an-env-file.md) record why the pieces fit this way.

## Create and remove only through `wt`

The hooks run only when `wt` creates or removes a worktree. A worktree made another way comes up without its build state, port, or databases. A worktree removed another way leaves its databases behind, with nothing left that records their names. Removing another way includes `git worktree remove`, Herdr's "Delete worktree checkout", and deleting the directory.

## Set up each machine once

1. Install worktrunk and jq: `brew install worktrunk jq`. The teardown uses jq to find a worktree's Herdr workspace.
2. Run `bin/link` from this repo. It links `config.toml` and `hooks/` into `~/.config/worktrunk/`. Run it before anything else writes a worktrunk config. `bin/link` never overwrites a real file, so it would skip the config, and the tracked config would never load. It also runs `wt config shell install fish`, which lets `wt switch` change your shell into the new worktree. That creates `functions/wt.fish` and `completions/wt.fish` under `~/.config/fish/`. This repo does not track those generated files, so install worktrunk before you run `bin/link`.

The first time `wt` runs a repo's own hooks, it asks you to approve them.

## Run the flow

**1. Create.** In Herdr, open a console in the repo's workspace, at the primary checkout, and run:

```sh
wt herdr <branch>
```

That creates the worktree and opens it in Herdr as its own workspace. Before `wt` returns, the hooks copy `_build` and `deps`, and write the worktree's port and database names to `.env.worktree`. A background step then fetches the branch's deps, and creates and migrates the databases. The fetch comes first because the copied `deps` match the primary checkout's `mix.lock`, and Mix refuses to set up the databases when the branch's lock differs. `wt config state logs get` lists the log files, and that step's log is `post-start/postgres.log`.

A failure in that background step raises a Herdr notification that names the branch and the log directory. The step's state is also recorded as `pending`, `running`, `ok`, or `failed` in `wt-post-start/` in the worktree's git directory. A Claude Code session that starts in the worktree reads the record through [`claude/hooks/post-start-status.sh`](../claude/hooks/post-start-status.sh). When the step is still running, the script tells the session to run it with `--wait` before it uses the databases. When the step failed, the script tells the session to report the failure, not repair it. A killed step can leave its record at `running`, so after nine minutes the script stops waiting and reports that the step recorded no outcome. After you fix the cause of a failure, run `wt hook post-start` in the worktree. That reruns setup and updates the record, which a repair by hand does not. When pre-start itself failed, the worktree has no database names, so the hook refuses to run. Run `wt hook pre-start` first in that case only, because it resets `.env.worktree` and copies build state again.

The workspace takes a short label: `zorn/issue-271-error-rate-without-scanners` shows as `#271 error rate`. Herdr's sidebar cuts long names off, so full issue branch names look alike there. Any other branch name becomes the label unchanged. Put the branch before any flags, because the alias reads the label from its first argument.

Keep the repo workspace's consoles out of the worktree directory. In Herdr 0.9.x, if one of them is inside the worktree, `herdr worktree open` can take over the repo's workspace instead of opening a new one ([herdrdev/herdr#4293](https://github.com/herdrdev/herdr/issues/4293)). `wt herdr` passes `--no-cd` to `wt switch` for this reason.

Outside Herdr, use `wt switch --create <branch>`, which changes your shell into the new worktree.

**2. Work.** Drive the agent in the new Herdr workspace. `mix phx.server` serves on the worktree's own port, which is `PORT` in `.env.worktree`. `mix test` runs against the worktree's own test database.

**3. Remove.** From the repo's console, run:

```sh
wt remove <branch>
```

The hook closes the worktree's Herdr workspace, which also stops anything still running in it. It then drops the worktree's dev and test databases and clears its stored database names and port. `wt` removes the worktree last, and deletes the branch when it is merged. `wt merge` runs the same teardown, because it removes the worktree too. Run from a console in the worktree's own workspace, either command leaves that workspace open, because closing it would stop `wt` mid-removal. Close it yourself afterward.

**4. Release and resume.** When a branch's pull request waits on review, you can remove the worktree and keep the pull request. The same steps abandon work whose pull request has closed. First run `git fetch`, so a commit pushed from elsewhere is available locally. When a merge deleted the branch, run `git fetch origin refs/pull/<n>/head` instead. Then check three things: the worktree has no uncommitted changes, the pull request's head commit is the worktree's `HEAD` or descends from it, and every agent in the worktree is idle, not working, waiting on a question, or in a state Herdr cannot tell. The first two mean GitHub holds every commit. Then, from the repo's console, run:

```sh
wt remove --foreground -D <branch>
```

The `-D` deletes the local branch, which is not merged. The remote branch and the pull request stay. `/dispatch release` runs the same checks and command.

To pick the work up again, run:

```sh
git fetch && wt herdr-resume <branch>
```

The fetch updates `origin/<branch>`. `wt herdr-resume` is `wt herdr` without `--create`, so it builds the branch from `origin/<branch>`. Do not use `wt herdr` here: with `--create`, `wt` ignores the remote branch and makes a new one from `main`, without the pull request's commits. A repo that opts in to databases gets new ones in the resumed worktree, so dev data from before the release is gone.

## When removal stops

When removal stops, the worktree and its databases stay in place. Only uncommitted changes stop it before the hook runs. Every other stop comes after the hook has closed the worktree's Herdr workspace, so reopen it with `herdr worktree open --path <worktree>` if you need it. If a drop had already started, a session there still reports that setup succeeded, so run `wt hook pre-start && wt hook post-start` to create the databases again. Each message says what to do.

| Message | What to do |
| --- | --- |
| `has uncommitted changes` | Commit or stash them, or run `wt remove --force <branch>` to discard them. |
| `could not drop the databases for this worktree` | A session is still connected, or the code does not compile. Close the session or fix the code, then retry. |
| `stored under branch <name>, but it is not on that branch now` | In the worktree, run `git switch <name>`, then retry. |
| `no branch stores their names` | Run the printed `wt remove --no-hooks` and the two `mix ecto.drop` commands. |

To give up on the teardown, `wt remove --no-hooks <branch>` removes the worktree without it. First note the database names, which are in the worktree's `.env.worktree`. Afterward, close the worktree's Herdr workspace, and drop both databases from the primary checkout:

```sh
DEV_DATABASE_NAME=<dev name> mix ecto.drop
MIX_ENV=test TEST_DATABASE_NAME=<test name> mix ecto.drop
```

## Opt a Phoenix app in

An app opts in with four changes in its own repo. [zorn/flick#194](https://github.com/zorn/flick/pull/194) shows each one.

- **`.worktreeinclude`** lists the gitignored files a new worktree needs: `_build/`, `deps/`, `assets/node_modules/`, and `.claude/settings.local.json`.
- **`.config/wt.toml`** calls `hooks/postgres names` in `[pre-start]` and `hooks/postgres create` in `[post-start]`. The header of [`hooks/postgres`](hooks/postgres) shows the exact lines. An app without a database leaves this file out.
- **`config/runtime.exs`** reads `.env.worktree` in dev and test. It uses `PORT`, `DEV_DATABASE_NAME`, and `TEST_DATABASE_NAME` when present, and keeps its defaults when the file is absent.
- **`.gitignore`** ignores `/.env.worktree`.

## What is here

- [`config.toml`](config.toml) registers the hooks and the `wt herdr` and `wt herdr-resume` aliases.
- [`hooks/pre-start`](hooks/pre-start) copies build state and writes the port, for any repo with a `mix.exs`.
- [`hooks/postgres`](hooks/postgres) names, creates, and drops per-worktree databases for an app that opts in. Its create step fetches deps first.
- [`hooks/lib/post-start-status`](hooks/lib/post-start-status) records how a hook's post-start step went, and raises the Herdr notification on a failure. `hooks/postgres` sources it.
- [`hooks/herdr`](hooks/herdr) closes a worktree's Herdr workspace.
- [`hooks/pre-remove`](hooks/pre-remove) runs the Herdr close, the database drop, and the port clear.
