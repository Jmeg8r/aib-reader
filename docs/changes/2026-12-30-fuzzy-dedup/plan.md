---
change: 2026-12-30-fuzzy-dedup
status: accepted
track: T1
intent: ./intent.md
linear: ASTGL-224
---
# Plan: stop fuzzy dedup hiding unrelated stories

## Files that change
- `aib_reader/dedup.py`, `aib_reader/api.py`
- `tests/test_dedup.py`, `tests/test_poll.py`
- `docs/reviews/2026-12-30-adversarial-review.md` (finding 1 marked fixed)

## Order of work
1. James accepts `evals.md`.
2. **Red commit.** The tests named in `evals.md`, nothing under `aib_reader/`.
3. `dedup.py`: titles are compared in lower case, with curly apostrophes made straight and
   spaces collapsed. `title_similarity` uses `token_sort_ratio`, which counts extra words
   against the match. The threshold goes from 92 to 85. `is_same_story` also needs the
   number words (defined in intent.md) to be the same in both titles, in order, exactly as the
   feed wrote them.
   A "- 9to5Mac" or "- 9to5Google" ending is removed from the title first.
4. `api.py`: `_store_with_dedup` picks the rule by feed. Same feed: `is_same_title`, both with a
   `published_at`, at most 12 hours apart. Different feed: `is_same_story`. Each
   hidden item is logged with both titles.
5. Replay the built rule on the live store, read-only, and compare with the intent.
6. Run every row of `evals.md`. Push, open a forge pull request, Codex review, merge.

## Risks
- **Some true repeats become visible**, for example "Tories plan..." and "Conservatives
  plan...", or a headline one site has reworded. Accepted: see the intent's constraint.
- **Some wrong matches remain across feeds**, for example "AWS named a Leader in..." and
  "Google is a Leader in..." at 87.2. True repeats in the store score as low as 85, so
  a higher threshold would show those too.
- **One different word can still match across feeds** when it is not a number word: "up" and
  "down", "minus" added, a number spelled out such as "two", or a sign or unit with a space
  between it and the number. This is the same limit as the line above. Within one feed, such words can
  still differ in capitals or apostrophe style, as in "5 Gb/s" and "5 GB/s".
- **Numbers written differently count as different**, for example "65 billion" and "65bn",
  "#403" and "403", "(2026)" and "2026", or an added "- News24". The repeat is then visible.
- **Two editions with one title can still be hidden when `published_at` is not the publish
  date.** It can be an update or creation date, or an incomplete date that the parser filled
  in. The store does not record which, and recording it needs a schema change.

## Agent pattern
none

## Proof
The rows of `evals.md`: each part of the rule, the 12-hour limit on both sides, a cross-feed
repeat that must stay hidden, tests before code, lint and the whole suite.

## Options not taken
- **Never match within a feed** (the review's suggestion): it would show the 410 stored pairs
  whose titles match after the clean-up in step 3 (408 match on case and outer spaces alone).
  278 of the 410 have `published_at` values at most 12 hours apart.
- **A 72-hour limit between feeds:** it changed none of the stored pairs, so it adds nothing.
- **A minimum title length:** whole-title scoring already separates the short titles seen,
  such as "D-Day" and "My Parents and D-Day" (40).

## Changed after review
- **Round 1:** the first build filled a missing date with the fetch time, sorted digit runs,
  and used `casefold`. Each one could hide different stories.
- **Round 2:** reading numbers out of titles kept missing forms (signs, ".5", "2hr30min"), so
  the code no longer reads them. It compares whole number words.
- **Round 3:** trimming marks from those words made "<50" equal ">50", so nothing is trimmed.
  The 9to5 exception also matched "9to5am", so it now names the two sites.
- **Round 4:** ignoring capitals made "5Gb/s" equal "5GB/s", so number words keep theirs.
- **Round 5:** straightening apostrophes had the same effect on those words, so they are now
  compared before any clean-up.
- **Round 8:** the wording said "digit", but the code checks any numeric character. The wording
  changed and a test with "½" was added. The rule did not change.
- **Round 9:** a docstring said titles are compared only with recent items in the same category.
  Survivors added earlier in the same call are compared too. That was already so before this
  change, so the wording was corrected and tests were added. The rule did not change.

The steps above describe the rule after all of these. `evals.md` did not change.
