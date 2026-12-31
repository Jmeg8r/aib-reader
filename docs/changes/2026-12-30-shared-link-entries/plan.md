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
- `aib_reader/models.py` (docstring only)
- `tests/test_shared_links.py` (new), `tests/test_store.py`
- `docs/reviews/2026-12-30-adversarial-review.md` (finding 2 marked fixed, with why its suggested
  fix was not used)

## Order of work
1. James accepts `evals.md`.
2. **Red commit.** The tests named in `evals.md`, nothing under `aib_reader/`.
3. `dedup.py`: a second id function that hashes the link and the guid together.
4. `fetcher.py`: after a feed is parsed, entries that share a link in that fetch and have different
   guids get that id. All others keep the id they get today.
5. `sqlite.py` and `api.py`: before storing, look at every row with the entry's link
   (`api._already_stored` holds the rule). Each feed's items are checked and stored in one write
   transaction, so nothing another poll stores can come between a check and the insert that
   relies on it. Which stored titles are compared does not change. Removing a feed is one write
   transaction too, so no item can end up hidden behind an item that is being deleted.
6. `api.py`: log an entry skipped because its feed has the link under another guid.
7. Replay on a copy of the live store and compare with the intent.
8. Run every row of `evals.md`. Push, open a forge pull request, Codex review, merge.

## Risks
- **An entry that is alone in its fetch can still be lost.** A feed that lists one entry at a time,
  always with the same link, looks the same as a feed that revised a story. No feed measured does
  this. The new log line makes it visible.
- **A feed that lists an old and a revised version of one story together** would now store both.
  No feed measured does this.
- **Two feeds that both list several entries on one link, with guids of their own,** would each
  store theirs. Entries with the same link and guid in both feeds are stored once.
- **A revised guid listed beside other entries of its page** is stored as a new entry.
- **An entry with no guid on a shared link** is judged by the link alone, so it is stored only if
  nothing on that link is stored yet.
- **A new feed's first fetch still leaves out entries older than its horizon,** shared link or not.
- **A missing entry is stored only when a fetch lists it with another entry of its page that has a different guid.** A feed
  that answers 304 (not modified) lists nothing, and if the other entry has left the feed the
  missing one is skipped, and logged. The entries added include older ones, such as podcast episodes
  from past years, whose dates keep them out of queries for recent items.
- **A poll holds the write lock while it stores one feed.** The longest was 0.24 s across two
  replays of the measured fetch. Other writers now wait up to 60 s for it, where the default was 5 s.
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
