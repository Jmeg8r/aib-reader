---
change: 2026-12-30-fuzzy-dedup
status: accepted
track: T1
author: james
accepted_by: claude
linear: ASTGL-224
source: conversation
build: done
chatprd:
chatprd_pushed_at:
chatprd_pushed_sha256:
chatprd_review:
chatprd_review_status:
chatprd_review_attempts: 0
risk: medium
risk_reason: "if the rule is too loose a consumer never sees a real story, with no error; if it is too strict the consumer sees a repeat"
touches:
  - aib_reader/api.py
  - aib_reader/dedup.py
  - tests/
  - docs/reviews/
  - docs/changes/2026-12-30-fuzzy-dedup/
---
# Intent: stop fuzzy dedup hiding unrelated stories

Track: T1, behavior changes inside one repo, with no schema change and no change to the
public API.

## Problem
Finding 1 of `docs/reviews/2026-12-30-adversarial-review.md`; James said "Start finding 1".

Two titles count as the same story when one contains the words of the other, or when they
differ by only a few characters. A hidden story does not appear in `fetch_recent_items` or
`search_items`, and nothing tells the consumer.

Measured read-only on the live store on 2026-12-30: 7,172 of 171,961 items are hidden.
3,354 of those are hidden behind an item from the same feed, and 2,946 of the 3,354 have a
different title from it, ignoring case and outer spaces. A random sample of 14 of the 2,946
was mostly different stories: an SAP security notice behind a Fortinet one, Amazon Linux
advisories behind other advisories, one day's puzzle hints behind another day's.

## Proposed outcome
A **number word** here is a word (split on whitespace) containing any numeric character: a digit,
or a character such as "½" or "Ⅳ".

- **Same feed:** an item is a repeat only if the title is the same (capitals and
  apostrophe style count only in number words) and the two were dated at most 12 hours
  apart. The date is the item's `published_at`, which is not always the publish date (see the
  risks in plan.md). If it is empty for either item, this rule does not match them.
- **Different feeds:** a "- 9to5Mac" or "- 9to5Google" ending is removed first. An item is
  then a repeat only if the titles are nearly the same as whole titles (extra words count
  against the match) and their number words are the same, in the same order.

## Affected users and systems
`aib-pipeline` and the MCP consumers will see more items. Applied to the pairs already
hidden, the new rule keeps 3,763 hidden and would have shown 3,409.

## Constraints
- No schema change, no change to a public function's arguments, no `mcp` import in the
  library path.
- When in doubt, show the item. A repeat is visible noise; a hidden story is lost silently.

## Out of scope
- **Items already hidden stay hidden.** Showing them again rewrites rows in the live store,
  so it needs its own change and James's approval.
- Which items a new one is compared with.
- Findings 2 and 5, and the other open findings.

## Success signals
- The rows of `evals.md` pass.
- Replayed on the live store read-only, the built rule gives counts in line with the ones
  above, and a sample of what it hides is read by hand.

## Open questions
None.
