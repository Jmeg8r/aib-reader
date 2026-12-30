---
change: 2026-12-30-shared-link-entries
status: accepted
track: T1
intent: ./intent.md
linear: ASTGL-226
---
# Plan: store every entry when a feed's entries share one link

## Files that change
- `aib_reader/dedup.py`, `aib_reader/fetcher.py`, `aib_reader/store/sqlite.py`, `aib_reader/api.py`
- `tests/test_shared_links.py` (new)
- `docs/reviews/2026-12-30-adversarial-review.md` (finding 2 marked fixed, with why its suggested
  fix was not used)

## Order of work
1. James accepts `evals.md`.
2. **Red commit.** The tests named in `evals.md`, nothing under `aib_reader/`.
3. `dedup.py`: a second id function that hashes the link and the guid together.
4. `fetcher.py`: after a feed is parsed, entries that share a link in that fetch and have different
   guids get that id. All others keep the id they get today.
5. `sqlite.py` and `api.py`: before storing, look for a row with the same feed, link and guid. If
   there is one, the entry is already stored under either id and is skipped.
6. `api.py`: log an entry skipped because its feed has the link under another guid.
7. Replay on a copy of the live store and compare with the intent.
8. Run every row of `evals.md`. Push, open a forge pull request, Codex review, merge.

## Risks
- **An entry that is alone in its fetch can still be lost.** A feed that lists one entry at a time,
  always with the same link, looks the same as a feed that revised a story. No feed measured does
  this. The new log line makes it visible.
- **A feed that lists an old and a revised version of one story together** would now store both.
  No feed measured does this.
- **The first poll adds older entries too,** such as podcast episodes from past years. Their dates
  keep them out of queries for recent items.
- **The skip log is noisy for feeds that revise guids:** about 15 lines a poll in the measured fetch.

## Agent pattern
none

## Proof
The rows of `evals.md`: shared links stored, nothing added by a second poll, old ids and marks kept,
two controls for what must stay one item, tests before code, lint and the whole suite.

## Options not taken
- **Key every item on feed and guid** (the review's suggestion). Against the measured fetch it would
  store 502 entries again or anew, where 46 are missing: 450 of the 502 have a link another feed
  already stored, and BBC News changes the guid when it revises a story. If ids already stored were
  changed to match, processed marks would no longer point at them.
- **Keep the part after `#` in the link.** It fixes the Google feed only. The podcast's links differ
  only in tracking parameters.
