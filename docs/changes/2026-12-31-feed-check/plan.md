---
change: 2026-12-31-feed-check
status: accepted
track: T1
intent: ./intent.md
linear: ASTGL-234
---
# Plan: count only real feeds as read, and stop one that never finishes

## Design
Both changes are in `aib_reader/fetcher.py`. The eval rows in brackets test the exact behavior.

- **A page that is not a feed (E1, E2).** `_is_feed` decides, from what feedparser found: a story
  with a title, link, id or summary, or a feed format together with a title, link or id for the feed
  itself. A page with no entries that feedparser calls malformed is refused before that, as it was.
- **A feed that never finishes (E3).** The request is cancelled after `FEED_DEADLINE_SECONDS`, or
  after the configured read timeout when that is longer.

## Limits
- An error message written as a feed, or as a story, counts as read. So does other XML that
  feedparser gives both a feed format and a title, link or id.
- A feed with no stories, title, link or id counts as failed. So can one that has only
  a link, when it also has a `<links>` element of its own: feedparser can then lose the link.
- The cancellation waits its turn behind other work in the process. An answer that completes in
  the meantime is kept, because throwing away a good one helps nobody.
- Feeds wait for each other when there are more than the concurrency setting allows, so a whole
  refresh can take longer than one feed's limit.

## Steps
1. Tests, red. → verify: the new cases fail, the controls pass
2. The change. → verify: every command row of `evals.md`
3. Codex review and forge CI, merge, then update the local checkout the pipeline runs

## Deviations
- Codex rounds 1 to 4 each found another page that passed, and round 4 found a real feed that a
  second XML parser refused. That parser is gone. The rule asks feedparser alone, for a story or
  for the feed's own title or link.
- The new failures are logged with the feed's id. Its URL can hold a key, and its title can be the
  URL.
- Codex round 5: feedparser opened a local file when a server answered with a file's name. It is
  now given the answer as a stream. An empty Atom feed with only a link to itself counts as read.
- Codex round 6: a feed can use an element name that feedparser also uses, such as `links`, and
  a blank link can hide a good one. Both made a real feed fail. The rule now looks
  at every link to the feed or its site, and only when feedparser has a list of them.
- Codex round 7: the same `<links>` element in another place still broke the check. The tests put
  three such elements around the title, link or id in every order. They ask for the right answer,
  except for a link beside a `<links>` element, where the limit above allows either. An id counts
  too, and an unexpected error is logged by feed id.
- Codex round 8, the last of the budget: a `<links>` element in one story made the whole feed fail,
  as it did before this change. The stories are now kept, though that one can lose its link inside
  feedparser. James allowed a ninth round for this on 2026-12-31.
- Codex round 9 found the same loss inside a story: a blank link after a good one emptied
  feedparser's link, so a feed of such stories was refused. The first fix also gave the story back
  its address, and round 10 showed that was wrong twice: a comments feed could become the address
  of two stories, and a stored story got a new id and was sent again. Now `_has_page_link` only
  answers whether a story has a page link, for the feed check. The story is read as on `main`,
  so it can still lose its address. James allowed rounds 10 and 11 on 2026-12-31.
- Codex round 11: a link marked alternate but typed as a feed or an image still counted as a
  page link. After a `<links>` element it became the address of two stories, and alone it made a
  catalog count as a feed. `_leads_to_a_page` now asks for one of the types feedparser itself
  takes for a page, in both places. James allowed round 12 on 2026-12-31.
