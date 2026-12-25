# Multi-user review baseline

Phoenix LiveView–first. The concern *names* — stale read, lost update, unhandled conflict — transfer off Phoenix even where the specific *fix* does not.

Read every write path in the diff as if two people act on the same resource at once, one in each browser tab, each holding the struct their page loaded. The second actor can also be a background job that runs while a person saves a change. The items fall into three groups. The server group applies to context functions and background jobs that write. The UI group applies to every LiveView and controller that calls those context functions or queues those jobs, whether the diff changes it or not. The test group applies to both.

## Server: the stored row decides

- Stale-struct guard — a state check (published? closed? still a draft?) reads the struct the caller passed in, not the stored row, so a tab that loaded it earlier acts on a stale state. → recheck the stored row under a lock inside the transaction, or fold the check into a conditional update.
- Repeatable one-shot transition — a transition meant to happen once (close, publish, approve) runs again from a second tab and overwrites the first timestamp. → `UPDATE … WHERE <column> IS NULL` through `update_all`, and return an error when no row matched.
- Read-modify-write without a lock — a value is read, changed in Elixir, and written back, so a concurrent writer's change is lost. → `lock: "FOR UPDATE"`, or an atomic `update_all`.
- Unguarded concurrent edits — two people can edit the same resource, with no `lock_version` and no stated choice of last-write-wins. → `Ecto.Changeset.optimistic_lock/3`, or a comment that records last-write-wins as deliberate.
- Job acts on a stale read — a background job reads a row early in its run, a person saves a change to the row while the job runs, and the job then cancels, sends, or writes based on the old value. → make the decision and its write one atomic step against the stored row: inside one transaction, re-read the row with `lock: "FOR UPDATE"`, decide from that read, and write before the commit, or use a conditional `update_all` that matches only a row still in the expected state. For a side effect that cannot be undone, such as a sent message, claim the row in that step, commit, and run the side effect after the commit. The person's save or cancel must check for the claim under the same row lock, and refuse or say the send is under way, because the job's lock ends before the send. The claim makes the send at most once, so a send that fails after the claim needs an alert or a person to notice it. When the provider takes an idempotency key, a retry may instead resend for a claimed row with that key, but only while the provider still remembers it. A follow-up run cannot undo a cancel or a send that already happened. For a job that recomputes a value from other rows, have the person's save queue a follow-up run, and keep two runs for one target from overlapping, such as with a per-target advisory lock held for the whole recompute, not a uniqueness rule that drops the queued run. A queue limited to one job is not enough on several nodes, because an open-source Oban limit applies per node. The follow-up run is needed because a lock on one row does not catch an edit to another row the job read.
- Duplicate-job guard drops a person's save — a uniqueness rule on jobs discards a new job that conflicts with a job already running, so a save made during the run never gets a run of its own. → leave running jobs out of the uniqueness check, or schedule a follow-up job when the new job conflicts.

## UI: the losing tab recovers

- Newly reachable error the UI doesn't handle — the context now returns an error the LiveView never saw before, and a `{:error, changeset}` match crashes on it. → handle every error the context can return, with a flash that says what happened.
- The losing tab keeps stale state — it shows a flash but keeps the old assigns, so it still offers buttons for a state that no longer exists. → reload the resource when a conflict error comes back.
- Other viewers never hear about the change — the transition sends no PubSub broadcast, or a page that shows the resource never subscribes, so other tabs show the old state until a refresh. → broadcast on the transition, and subscribe where the resource is shown.

## Tests: the stale struct is exercised

- Guarded transition with no stale-struct test — nothing calls the function with a struct that is out of date. → load the struct, change the row underneath it, then call the function and assert the error. A real two-process race test is costly under the SQL sandbox, so this is the cheap proxy.
