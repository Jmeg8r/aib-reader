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
   against the match. The threshold goes from 92 to 85. `is_same_story` also needs every
   word with a digit to be the same in both titles, as written and in order. Quotes and
   brackets around the word and punctuation after it do not count. A 9to5Mac or 9to5Google
   ending is removed from the title first.
4. `api.py`: `_store_with_dedup` picks the rule by feed. Same feed: same title, both with a
   `published_at`, at most 12 hours apart. Different feed: `is_same_story`. Each
   hidden item is logged with both titles.
5. Replay the built rule on the live store, read-only, and compare with the intent.
6. Run every row of `evals.md`. Push, open a forge pull request, Codex review, merge.

## Risks
- **Some true repeats become visible**, for example "Tories plan..." and "Conservatives
  plan...", or a headline one site has reworded. Accepted: see the intent's constraint.
- **Some wrong matches remain across feeds**, for example "AWS named a Leader in..." and
  "Google is a Leader in..." at 87.2. No threshold separates these from true repeats, which
  score as low as 85.
- **One different word can still match across feeds** when it has no digit: "up" and "down",
  "minus" added, or a number written as a word. This is the same limit as the line above.
- **Numbers written differently count as different**, for example "65 billion" and "65bn",
  "#403" and "403", or an added "- News24". The repeat is then visible.
- **Two editions with one title can still be hidden in a feed that gives only update dates**,
  if both were updated within 12 hours. The store does not record which date a feed gave,
  and recording it needs a schema change.

## Agent pattern
none

## Proof
The rows of `evals.md`: each part of the rule, the 12-hour limit on both sides, a cross-feed
repeat that must stay hidden, tests before code, lint and the whole suite.

## Options not taken
- **Never match within a feed** (the review's suggestion): it would show the 410 stored pairs
  whose titles match after the clean-up in step 3 (408 match on case and outer spaces alone).
  278 of the 410 were published within 12 hours of each other.
- **A 72-hour limit between feeds:** it changed none of the stored pairs, so it adds nothing.
- **A minimum title length:** whole-title scoring already separates the short titles seen,
  such as "D-Day" and "My Parents and D-Day" (40).

## Changed after review
- **Round 1:** the first build filled a missing date with the fetch time, sorted digit runs,
  and used `casefold`. Each one hid different stories.
- **Round 2:** reading numbers out of titles kept missing forms (signs, ".5", "2hr30min"), so
  the code no longer reads them. It compares whole words that contain a digit.

The steps above describe the rule after both. `evals.md` did not change.
