---
change: 2026-12-30-shared-link-entries
status: accepted
track: T1
author: james
accepted_by: claude
linear: ASTGL-226
source: conversation
build: not-started
chatprd:
chatprd_pushed_at:
chatprd_pushed_sha256:
chatprd_review:
chatprd_review_status:
chatprd_review_attempts: 0
risk: medium
risk_reason: "a rule that is too narrow keeps losing entries with no error; one that is too wide stores the same story again under a new id"
touches:
  - aib_reader/api.py
  - aib_reader/dedup.py
  - aib_reader/fetcher.py
  - aib_reader/store/sqlite.py
  - tests/
  - docs/reviews/
  - docs/changes/2026-12-30-shared-link-entries/
---
# Intent: store every entry when a feed's entries share one link

Track: T1, behavior changes inside one repo, with no schema change and no change to the
public API.

## Problem
Finding 2 of `docs/reviews/2026-12-30-adversarial-review.md`; James said "Start finding 2".

An item's id comes from its link alone, as `dedup.canonical_url` normalizes it. For the links
measured below, that removes tracking parameters and the part after `#`. When several entries of a feed point at one
page, the first is stored and the others are dropped as exact duplicates, with no log line. They never reach the database.

Measured on 2026-12-30 by fetching all 296 active feeds once and comparing with the live store,
read-only. 205 answered, with 7,149 entries. Two feeds lose entries, 46 in that fetch:
- **Google Cloud release notes:** 30 entries, one page. The store holds one item from this feed,
  dated 2 June 2026. None of the 30 current entries is stored.
- **The Peter Attia Drive:** 16 episodes that share a page with another episode, such as
  rebroadcasts.

The 91 feeds that did not answer could not be measured.

## Proposed outcome
This is about entries that reach storage. The first fetch of a new feed still leaves out entries
older than its horizon (14 days by default).

- When two or more entries in one fetch of a feed have the same link and different guids, each
  is stored as its own item. The title rules can still hide one of them as a repeat.
- Every item already stored keeps its id, and so its processed marks. An entry already stored is
  not stored again when its link becomes shared, or when it later appears alone.
- Everything else stays as it is: an entry that does not share its link within its fetch is
  stored only if no feed has stored that link.
- When an entry is skipped because its feed already has that link under another guid, the log
  says so.

## Affected users and systems
`aib-pipeline` and the MCP consumers. A missing entry of a feed that has been fetched before is
stored when a fetch lists it with another entry of its page that has a different guid. Queries
then treat it like any other item: the title rules, the time window, the category and processed
marks can each leave it out.

## Constraints
- No schema change, no change to a public function's arguments, no `mcp` import in the
  library path.
- No existing row is rewritten.

## Out of scope
- Entries that have already left a feed. They were never stored, so they cannot be recovered.
- Finding 5, finding 8 and the other open findings.

## Success signals
- The rows of `evals.md` pass.
- Stored twice into a copy of the live store, the measured fetch adds the 46 entries the first
  time and nothing the second time, and every old id and mark is still there.

## Open questions
None.
