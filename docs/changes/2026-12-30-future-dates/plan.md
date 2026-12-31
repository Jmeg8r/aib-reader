---
change: 2026-12-30-future-dates
status: accepted
track: T1
intent: ./intent.md
linear: ASTGL-228
---
# Plan: rank a future-dated story by when it was fetched

## Order of work
1. James accepts `evals.md`.
2. **Red commit.** The tests in `tests/test_store.py`, nothing under `aib_reader/`.
3. `aib_reader/store/sqlite.py`: one constant, `_ITEM_TIME`, replaces the expression in all
   seven places that filter or sort by date. `CLAUDE.md` states the rule beside the existing one.
4. Break each of the seven uses on purpose, run every row of `evals.md`, push, open a forge
   pull request, Codex review, merge.

## Risks
- **The date index does not serve the new expression.** It did not serve the old one either,
  which also wrapped the column.
- **Duplicate grouping is stored.** The new rule can change which story a newly fetched
  duplicate is filed under. Rows already stored are not regrouped.

## Agent pattern
none

## Proof
The rows of `evals.md`.
