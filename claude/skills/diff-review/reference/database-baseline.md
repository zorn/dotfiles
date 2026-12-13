# Database review baseline

Ecto/Postgres-first. The concern *names* — N+1, unbounded query, missing index, missing transaction — transfer off Ecto even where the specific *fix* does not.

Each concern is keyed to a signal in the diff: migration files trigger migration safety and migration reversibility; query and `Repo.` code trigger transaction consistency and query performance; a value removed from an allowed list triggers the retired-value concern.

## Migration safety

Defers to project tooling. If the project depends on [`excellent_migrations`](https://github.com/Artur-Sulej/excellent_migrations) or wires the equivalent Ecto Credo checks, skip this concern rather than applying the items below. Otherwise apply them.

- Non-concurrent index — `create index` locks writes for the whole build. → `concurrently: true` with `@disable_ddl_transaction` and `@disable_migration_lock`.
- Column with a default on older engines, or `NOT NULL` on an existing column — table rewrite or full scan under lock. → add nullable first, backfill, then constrain.
- FK or check constraint validated in place — the validation scans and locks the table. → add with `validate: false`, then validate in a later migration.
- Column or table rename or drop while old code still runs — the running app version breaks the moment the schema changes. → schema-only rename via `source:`, or add-new / backfill / drop-old across deploys; drop only after the field has left the Ecto schema.
- Column type change — rewrites the table. → new column, dual-write, backfill, swap reads, drop old.
- Backfill inside the migration transaction, or unthrottled — locks rows for the whole migration, or spikes DB CPU. → `@disable_ddl_transaction`, keyset-batch with `update_all`, sleep between batches.
- Live schema module used in a data migration — the schema drifts from the table and breaks re-runs. → raw SQL or an inline snapshot schema; keep backfills in their own file, with `flush()` between DDL and data.
- `json` column — no equality operator, breaks `SELECT DISTINCT` and comparisons. → use `jsonb`.

## Migration reversibility

Always applies, even when the migration-safety deferral above skips that concern. Safety tooling such as `excellent_migrations` flags unsafe DDL but does not check that a migration rolls back, and a `change` migration hides an irreversible step until someone runs `mix ecto.rollback`.

- `execute/1` inside `change` — Ecto cannot reverse raw SQL, so the rollback raises. → `execute/2` with the down SQL, or split into `up` and `down`.
- `remove` with no type inside `change` — Ecto cannot re-add a column it knows nothing about. → `remove :field, :type, opts`.
- `modify` with no `:from` inside `change` — Ecto cannot restore the old type or options. → `modify :field, :new_type, from: :old_type`.
- `drop table` or `drop_if_exists` inside `change` — the table's definition is gone, so nothing can recreate it. → `up` and `down`, with `down` recreating the table.
- `up` with a `down` that does not undo all of it — the rollback runs but leaves a column, index, or constraint behind. → make `down` the exact mirror of `up`.
- An irreversible migration with no explicit `down` — a rollback fails with Ecto's generic error, or silently does nothing. → when the change truly cannot be undone, such as dropping a column that holds data, write a `down` that raises `Ecto.MigrationError` with the reason.

## Retired value

Always applies, even when the migration-safety deferral above skips that concern. Removing or renaming a value in an allowed list leaves every stored row that holds the value in place, and no migration tool checks for it. The signal is a value removed from a `validate_inclusion` list, an `Ecto.Enum` `values:`, an `in` guard over a literal list, a module attribute used in any of those, a check constraint, a Postgres enum type, or the equivalent on another stack. A rename counts, because it removes the old value. Skip a list whose every use is unstored, such as a filter, a params schema, or a form-only embedded schema. Also skip a list of field names, such as `@required_fields`, because its entries name columns, not stored values.

- Load crash — an `Ecto.Enum` field cannot load a value that is missing from `values:`, so every query that loads the row raises.
- Clause crash — a guard, `case`, or multi-clause function on the field that has no clause for the value and no catch-all raises `FunctionClauseError` or `CaseClauseError` for every row that holds the value.
- Display — a label lookup that falls back to the raw value shows it in lists, profiles, and audit history. Audit history keeps the value forever, even after every live row is migrated off the value.
- Permissions — a predicate that matched the value now matches nothing, so an account that holds the value silently drops below the lowest remaining tier.
- Filters — a filter parsed against the allowed list can no longer select the rows that still hold the value.
- Edits — an edit form whose picker no longer offers the value submits a different one, so saving the record silently changes the field. On a stack that validates unchanged fields, such as Rails, every other save of such a row, one that does not go through the picker, fails as well.
- Failed migration — narrowing a validated check constraint or a Postgres enum type checks the existing rows, so the migration aborts mid-deploy while any row holds the value. A constraint added `NOT VALID` lets the migration pass, and the next update to such a row fails at the database instead, as does the later migration that validates the constraint.
- Rolling deploys — a data migration that runs at deploy start misses the rows that old nodes write during the rollout, because the old nodes still accept the value.

The default fix for all of them is a staged removal across three deploys, four for a rename. It adapts the "Removing a column" and "Renaming a column" recipes in [Safe Ecto Migrations](https://fly.io/phoenix-files/migration-recipes/), which cover columns, not values:

0. For a rename only, add the new value and its label in a deploy of their own, so every node can load the new value before any node writes it.
1. Stop new writes. Reject a new assignment of the value on every write path: changesets, `insert_all` and `update_all`, raw SQL, and seeds. Take it out of pickers as a new choice, but keep it as the selected option on a record that already holds it, so an unrelated save does not silently change the field. Keep it in the allowed list with its label, so a row that already holds it still loads and saves.
2. Migrate the stored rows.
3. Remove the value from the allowed list. Keep its label wherever audit history stores the value.

The alternative is an accepted risk: the spec, a commit message, or the PR body records an aggregate count of the rows that hold the value, and the decision to accept that risk. A crash, from an `Ecto.Enum` or a match with no catch-all, has no accepted risk. Old nodes still write the value during the rollout, even when the count is zero, and a crash is not acceptable at any scale. When the diff is the third stage, the spec, a commit message, or the PR body links the earlier stage that migrated the rows instead. Report the finding either way; the reviewer decides Keep from the spec, commit messages, and PR body.

## Transaction consistency

Leave races between two people, or between a person and a background job, to the Multi-user axis. This concern covers concurrent writes between jobs or processes.

- Read-modify-write without a lock in a job or process — an Oban worker or GenServer reads a value, changes it in Elixir, and writes it back, so a concurrent writer's change is lost. → `lock: "FOR UPDATE"`, or an atomic `update_all`.
- Dependent writes with no transaction — a mid-sequence failure leaves partial state. → wrap in `Ecto.Multi` / `Repo.transaction`.
- Side effects (email, Oban job, HTTP call) fired inside the transaction — a later rollback can't recall them. → enqueue after commit.

## Query performance

- N+1 — a query issued per row of a prior result, or a missing `preload`. → preload the association, or join.
- Unbounded query — a whole table loaded, or a list endpoint with no `limit`. → paginate or cap.
- New frequent query pattern with no supporting index — a sequential scan. → add the index, concurrently.
