#!/usr/bin/env bash
#
# Tell a Claude Code session how its worktree's post-start steps went.
#
# worktrunk/hooks/lib/post-start-status records each step in the worktree's
# git directory. wt runs those steps in the background, so one is often still
# running when an agent starts in a new worktree.
#
#   (no argument)  the SessionStart hook: report each step's state. Silent
#                  where no hook left a record, because it runs in every
#                  session.
#   --wait         for the agent, before its first database use: wait for
#                  every step, then exit nonzero unless all succeeded.

set -euo pipefail

# Outside a git repo, or in one no hook has touched, there are no records.
git_dir="$(git rev-parse --absolute-git-dir 2>/dev/null)" || git_dir=""
records="$git_dir/wt-post-start"

# Nine minutes covers a fresh deps fetch and a seed. A step still running
# then is stuck, not slow. Tests set POST_START_WAIT_SECONDS to
# shorten the limit.
limit="${POST_START_WAIT_SECONDS:-540}"
minutes=$(((limit + 59) / 60))
# The Bash tool defaults to two minutes and allows at most ten.
timeout_ms=$(((limit + 60) * 1000))

# One `<hook> <state> <detail>` line per record. The detail is an exit status
# for `failed`, and otherwise a time or nothing. A step past the limit gets
# its own state, so nothing waits on it:
#   unstarted  `pending`, but post-start never followed, such as after a
#              later pre-start hook failed.
#   stopped    `running`, but a SIGKILL or a crash skipped the exit trap. An
#              unrecognized record reads the same way.
states() {
  local file state detail
  [ -n "$git_dir" ] || return 0
  for file in "$records"/*; do
    # Hook names have no dot. A name with one is the writer's temporary file.
    case "${file##*/}" in *.* | '*') continue ;; esac
    state=""
    detail=""
    read -r state detail <"$file" || true
    case "$state" in
      ok | failed | dropped) ;;
      pending | running)
        if [[ ! "$detail" =~ ^[0-9]+$ ]] || [ $(($(date +%s) - detail)) -ge "$limit" ]; then
          if [ "$state" = pending ]; then state=unstarted; else state=stopped; fi
        fi
        ;;
      *) state=stopped ;;
    esac
    printf '%s %s %s\n' "${file##*/}" "$state" "$detail"
  done
}

# The backticks in these messages are literal, marking each command to run.
# shellcheck disable=SC2016
stop_advice() {
  printf 'The databases for this worktree may be missing or incomplete.\n'
  printf 'Tell the user before you run anything that needs the databases.\n'
  printf 'Do not try to repair the setup yourself.\n'
  printf '`wt config state logs get` lists the post-start log. Once the user fixes\n'
  printf 'the cause, they can run `wt hook post-start` in the worktree. It reruns\n'
  printf 'setup and updates this report.\n'
}

report_ended() {
  case "$2" in
    ok)
      printf 'Worktree setup finished: %s post-start succeeded.\n' "$1"
      return
      ;;
    failed)
      printf 'Worktree setup failed: %s post-start exited %s.\n' "$1" "$3"
      ;;
    dropped)
      printf 'Worktree databases dropped: a removal started to drop the %s databases, then stopped.\n' "$1"
      ;;
    stopped)
      printf 'Worktree setup stopped: %s post-start recorded no outcome.\n' "$1"
      ;;
    unstarted)
      printf 'Worktree setup never ran: %s post-start did not start after pre-start.\n' "$1"
      ;;
  esac
  stop_advice
}

# shellcheck disable=SC2016
report_unfinished() {
  printf 'Worktree setup is still running in the background (%s post-start).\n' "$1"
  printf 'Before the first command that uses the databases, such as tests,\n'
  printf 'migrations, or the server, run `~/.claude/hooks/post-start-status.sh --wait`.\n'
  printf 'Give that Bash call a timeout of %s ms, because it can wait up to\n' "$timeout_ms"
  printf '%s minutes. It returns once setup finishes, and fails if setup failed.\n' "$minutes"
}

report() {
  local name state detail
  while read -r name state detail; do
    case "$state" in
      pending | running) report_unfinished "$name" ;;
      *) report_ended "$name" "$state" "$detail" ;;
    esac
  done < <(states)
}

wait_for_steps() {
  local deadline=$((SECONDS + limit)) current name state detail status=0
  # Captured, not piped into `grep -q`, for the reason hooks/herdr gives.
  current="$(states)"
  while grep -qE '^[^ ]+ (pending|running) ' <<<"$current" && [ "$SECONDS" -lt "$deadline" ]; do
    sleep 1
    current="$(states)"
  done

  # The agent's shell may have left the worktree. Success here would send it on
  # to databases that are still being created.
  if [ -z "$current" ]; then
    printf 'No worktree setup is recorded for %s. Run this from the worktree.\n' "$PWD"
    return 1
  fi

  while read -r name state detail; do
    case "$state" in
      pending | running)
        printf '%s post-start is still running after a wait of %s minutes.\n' "$name" "$minutes"
        stop_advice
        ;;
      *) report_ended "$name" "$state" "$detail" ;;
    esac
    [ "$state" = ok ] || status=1
  done <<<"$current"
  return "$status"
}

case "${1:-}" in
  '') report ;;
  --wait) wait_for_steps ;;
  *)
    printf 'usage: %s [--wait]\n' "${0##*/}" >&2
    exit 64
    ;;
esac
