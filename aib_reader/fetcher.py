"""Feed fetching.

The ``Fetcher`` Protocol abstracts retrieval so the store/dedup layers don't care
how bytes arrive. The v1 implementation is a bounded-async httpx client with
conditional GET (ETag / Last-Modified), per-feed timeout, and per-feed error
isolation — one bad feed never aborts the whole ingest.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from io import BytesIO
from typing import Protocol
from urllib.parse import unquote, urlencode, urlsplit

import feedparser
import httpx

from aib_reader._logging import get_logger
from aib_reader._time import now_utc
from aib_reader.dedup import canonical_url, content_hash, item_surrogate_id, shared_link_item_id
from aib_reader.models import Feed, Item

log = get_logger(__name__)


# WHAT: the legacy Reddit API host that Feedly exports subscriptions against.
# WHY: api.reddit.com 403s unauthenticated clients (OAuth-only now), and Feedly's
# paths there (/subreddit/<X>, /search/<q>;<sort>/<uuid>) aren't real RSS endpoints
# anyway. Reddit serves working public RSS from www.reddit.com. See normalize_feed_url.
_REDDIT_API_HOST = "api.reddit.com"


def normalize_feed_url(url: str) -> str:
    """Rewrite known unfetchable feed-host quirks to a working RSS endpoint.

    Currently handles Feedly's ``api.reddit.com`` export forms, translating them to
    the public ``www.reddit.com`` RSS endpoints that actually serve XML:

    - ``api.reddit.com/subreddit/<name>``        -> ``www.reddit.com/r/<name>/.rss``
    - ``api.reddit.com/subreddit/<name>;top``    -> ``.../r/<name>/top/.rss?t=day``
    - ``api.reddit.com/subreddit/<name>;<sort>`` -> ``.../r/<name>/<sort>/.rss``
    - ``api.reddit.com/search/<q>;<sort>/<uuid>``-> ``.../search.rss?q=<q>&sort=<sort>``

    Anything else — including already-correct ``www.reddit.com/.../.rss`` URLs and
    every non-Reddit feed — is returned unchanged. Pure and side-effect free so the
    fetcher can log the rewrite and tests can assert it directly.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return url

    if (parts.hostname or "").lower() != _REDDIT_API_HOST:
        return url

    path = parts.path.strip("/")

    if path.startswith("subreddit/"):
        # spec is "<name>" or "<name>;<sort>" (Feedly's sort suffix).
        name, _, sort = path[len("subreddit/"):].partition(";")
        name = name.strip("/")
        if not name:
            return url  # malformed; leave it for the caller to error on
        if sort == "top":
            # "top" needs a time window; "day" matches Feedly's default top feed.
            return f"https://www.reddit.com/r/{name}/top/.rss?t=day"
        if sort:
            return f"https://www.reddit.com/r/{name}/{sort}/.rss"
        return f"https://www.reddit.com/r/{name}/.rss"

    if path.startswith("search/"):
        # spec is "<query>;<sort>" optionally followed by "/<feedly-uuid>" — drop the uuid.
        spec = path[len("search/"):].split("/", 1)[0]
        query_raw, _, sort = spec.partition(";")
        # Feedly percent-encodes the query (e.g. "Home%20Assistant"); decode then re-encode
        # cleanly to avoid double-encoding.
        params = {"q": unquote(query_raw)}
        if sort:
            params["sort"] = sort
        return f"https://www.reddit.com/search.rss?{urlencode(params)}"

    return url


@dataclass
class FetchResult:
    """Outcome of polling one feed. ``ok=False`` carries the error, never raises
    out of the batch — that's how per-feed isolation works."""

    feed_id: str
    ok: bool
    items: list[Item] = field(default_factory=list)
    status: int | None = None
    not_modified: bool = False  # 304 from conditional GET
    etag: str | None = None
    modified: str | None = None
    error: str | None = None


class Fetcher(Protocol):
    async def fetch_feed(self, feed: Feed) -> FetchResult:
        """Poll a single feed. Must not raise for network/parse errors —
        return ``FetchResult(ok=False, error=...)`` instead."""
        ...


def _struct_time_to_utc(st: time.struct_time | None) -> datetime | None:
    """Convert a feedparser ``*_parsed`` struct_time (always UTC) to an aware UTC
    datetime, or None."""
    if st is None:
        return None
    try:
        return datetime(*st[:6], tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def _parse_entry_date(entry: feedparser.FeedParserDict, *, feed_title: str | None) -> datetime | None:
    """Port of Horizon's date-parsing fallback chain, hardened.

    Prefer the structured ``*_parsed`` fields (already UTC) in published → updated
    → created order; fall back to string parsing. Returns None (and logs a
    warning) when no usable date exists — the caller stores NULL and queries
    coalesce to ``fetched_at`` so the item never silently vanishes from a
    time-window query.
    """
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        dt = _struct_time_to_utc(entry.get(key))
        if dt is not None:
            return dt

    # String fallback via dateutil (handles odd but parseable formats).
    from dateutil import parser as _dateparser

    for key in ("published", "updated", "created"):
        raw = entry.get(key)
        if raw:
            try:
                parsed = _dateparser.parse(raw)
                return parsed.astimezone(timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
            except (ValueError, OverflowError, TypeError):
                continue

    log.warning("no parseable date for entry %r in feed %s — will fall back to fetched_at",
                entry.get("title", "<untitled>"), feed_title)
    return None


# The types of link feedparser itself takes for a page, with the short names it also accepts.
_PAGE_TYPES = frozenset({"text/html", "application/xhtml+xml", "html", "xhtml"})


def _leads_to_a_page(link: dict) -> bool:
    """True if the link is to the page itself, not to a feed, a file or the feed's own address.

    feedparser has already put the type in lower case, and given a link without one text/html.
    """
    return link.get("rel") == "alternate" and link.get("type") in _PAGE_TYPES


def _text(source: feedparser.FeedParserDict, part: str) -> str | None:
    """The field's text without surrounding space, or None if it holds none.

    After an element called <links>, feedparser gives a link as a mapping. Its address is used
    when it leads to the page itself, as it is for a link given as text.
    """
    value = source.get(part)
    if isinstance(value, dict):
        value = value.get("href") if _leads_to_a_page(value) else None
    return (value.strip() or None) if isinstance(value, str) else None


def _entry_to_item(entry: feedparser.FeedParserDict, feed: Feed, fetched_at: datetime) -> Item:
    """Build a contract ``Item`` from a feedparser entry, computing its dedup id."""
    url = _text(entry, "link")
    guid = _text(entry, "id")
    title = _text(entry, "title")
    summary = _text(entry, "summary")
    author = _text(entry, "author")

    canon = canonical_url(url) if url else ""
    chash = content_hash(title, summary)
    surrogate = item_surrogate_id(canon or None, guid, chash)

    return Item(
        id=surrogate,
        feed_id=feed.id,
        feed_title=feed.title,
        url=url,
        canonical_url=canon or None,
        title=title,
        summary=summary,
        author=author,
        guid=guid,
        published_at=_parse_entry_date(entry, feed_title=feed.title),
        fetched_at=fetched_at,
        categories=list(feed.categories),
    )


def _separate_shared_links(items: list[Item]) -> None:
    """Give each entry its own id (``shared_link_item_id``) when entries of this fetch have
    the same canonical link and different guids. Every other entry keeps its id, and so
    does an entry with no guid.

    WHY only within one fetch: some feeds change the guid when they revise a story, so a
    new guid on a link stored earlier may be the same story. Entries listed side by side
    are taken to be different ones."""
    guids: dict[str, set[str]] = {}
    for it in items:
        if it.canonical_url and it.guid:
            guids.setdefault(it.canonical_url, set()).add(it.guid)
    for it in items:
        if it.canonical_url and it.guid and len(guids[it.canonical_url]) > 1:
            it.id = shared_link_item_id(it.canonical_url, it.guid)


# After this long, or the configured timeout if that is longer, one feed's request is cancelled.
# The configured timeout alone is for each read, so a feed that keeps sending a little never
# reaches it. An answer that completes before the cancellation arrives is kept.
FEED_DEADLINE_SECONDS = 60.0


def _has_any(source: feedparser.FeedParserDict, *parts: str) -> bool:
    """True if one of these fields holds text."""
    return any(_text(source, part) for part in parts)


def _has_page_link(entry: feedparser.FeedParserDict) -> bool:
    """True if the story links to a page, even when a later blank link has emptied its link.

    WHY only a yes or no: the story itself is read as before, so no story's address or id changes.
    """
    links = entry.get("links")
    return _has_any(entry, "link") or (isinstance(links, list) and any(
        _leads_to_a_page(link) and _has_any(link, "href") for link in links
    ))


def _has_own_link(feed: feedparser.FeedParserDict) -> bool:
    """True if the feed links to itself or its site, even when a later link is blank.

    A feed's own <links> element takes the place of feedparser's list, and its links can be lost.
    """
    links = feed.get("links")
    return isinstance(links, list) and any(
        link.get("rel") in ("self", "alternate") and _has_any(link, "href") for link in links
    )


def _is_feed(parsed: feedparser.FeedParserDict) -> bool:
    """True if the page holds a story, or describes itself the way a feed does.

    WHY not the format feedparser names, alone: it names one for a login page that only
    mentions the Atom namespace, and for other XML whose elements are called rss or feed. A
    title, link or id for the feed itself is what such pages usually lack.
    """
    if any(
        _has_any(e, "title", "id", "summary") or _has_page_link(e) for e in parsed.entries
    ):
        return True
    return bool(parsed.get("version")) and (
        _has_any(parsed.feed, "title", "link", "id") or _has_own_link(parsed.feed)
    )


class HttpxFetcher:
    """Bounded-async httpx fetcher with conditional GET and per-feed isolation."""

    def __init__(
        self,
        *,
        user_agent: str,
        timeout: float,
        concurrency: int,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.user_agent = user_agent
        self.timeout = timeout
        self.concurrency = concurrency
        self.deadline = max(FEED_DEADLINE_SECONDS, timeout)
        # WHY: tests inject an httpx.MockTransport so unit tests never hit the network.
        self.transport = transport

    def _new_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            headers={"User-Agent": self.user_agent},
            timeout=self.timeout,
            follow_redirects=True,
            transport=self.transport,
        )

    async def fetch_feed(self, feed: Feed, *, client: httpx.AsyncClient | None = None) -> FetchResult:
        own_client = client is None
        if own_client:
            client = self._new_client()
        try:
            return await self._fetch_one(feed, client)
        finally:
            if own_client:
                await client.aclose()

    async def _fetch_one(self, feed: Feed, client: httpx.AsyncClient) -> FetchResult:
        headers: dict[str, str] = {}
        if feed.etag:
            headers["If-None-Match"] = feed.etag
        if feed.modified:
            headers["If-Modified-Since"] = feed.modified

        request_url = normalize_feed_url(feed.url)
        if request_url != feed.url:
            log.info("normalized feed url %s -> %s", feed.url, request_url)

        try:
            async with asyncio.timeout(self.deadline):
                resp = await client.get(request_url, headers=headers)
        except TimeoutError:
            error = f"no complete answer within {self.deadline:g} seconds"
            log.warning("feed %s: %s", feed.id, error)
            return FetchResult(feed_id=feed.id, ok=False, error=error)
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
            # WHY the two extra types: a malformed feed URL raises httpx.InvalidURL
            # or ValueError before any request is sent, and neither is an
            # httpx.HTTPError. Uncaught, one bad URL aborted the whole batch.
            return FetchResult(feed_id=feed.id, ok=False, error=f"{type(exc).__name__}: {exc}")

        if resp.status_code == 304:
            log.debug("feed %s not modified (304)", feed.title or feed.url)
            # WHY echo the validators: the caller stores whatever this result
            # carries, so an empty 304 result cleared them and made the next
            # poll unconditional. A 304 may also send fresh validators.
            return FetchResult(
                feed_id=feed.id,
                ok=True,
                status=304,
                not_modified=True,
                etag=resp.headers.get("ETag") or feed.etag,
                modified=resp.headers.get("Last-Modified") or feed.modified,
            )

        if resp.status_code >= 400:
            return FetchResult(
                feed_id=feed.id, ok=False, status=resp.status_code,
                error=f"HTTP {resp.status_code}",
            )

        fetched_at = now_utc()
        try:
            # As a stream: feedparser takes plain bytes for a file name first, and would open it.
            parsed = feedparser.parse(BytesIO(resp.content))
        except Exception as exc:  # feedparser is tolerant but guard anyway
            return FetchResult(feed_id=feed.id, ok=False, status=resp.status_code,
                               error=f"parse error: {type(exc).__name__}: {exc}")

        # feedparser sets .bozo on malformed XML but usually still yields entries;
        # only treat it as failure when nothing was salvageable.
        if parsed.bozo and not parsed.entries:
            reason = getattr(parsed, "bozo_exception", "malformed feed")
            log.warning("feed %s: unparseable: %s", feed.id, reason)
            return FetchResult(feed_id=feed.id, ok=False, status=resp.status_code,
                               error=f"unparseable: {reason}")

        if not _is_feed(parsed):
            log.warning("feed %s: the page is not a feed", feed.id)
            return FetchResult(feed_id=feed.id, ok=False, status=resp.status_code,
                               error="the page is not a feed")

        items = [_entry_to_item(e, feed, fetched_at) for e in parsed.entries]
        _separate_shared_links(items)
        log.info("fetched %s: %d entries (status %d)", feed.title or feed.url, len(items), resp.status_code)
        return FetchResult(
            feed_id=feed.id,
            ok=True,
            items=items,
            status=resp.status_code,
            etag=resp.headers.get("ETag"),
            modified=resp.headers.get("Last-Modified"),
        )

    async def fetch_many(self, feeds: list[Feed]) -> list[FetchResult]:
        """Poll feeds concurrently, bounded by a semaphore. One shared client."""
        sem = asyncio.Semaphore(self.concurrency)
        async with self._new_client() as client:

            async def _guarded(feed: Feed) -> FetchResult:
                async with sem:
                    try:
                        return await self._fetch_one(feed, client)
                    except Exception as exc:  # per-feed isolation boundary
                        # WHY a catch-all here: one feed must never abort the
                        # batch. Logged with its traceback, then reported as a
                        # failed feed so it shows up in `doctor`.
                        log.exception("unexpected error fetching feed %s", feed.id)
                        return FetchResult(
                            feed_id=feed.id, ok=False, error=f"{type(exc).__name__}: {exc}"
                        )

            return await asyncio.gather(*(_guarded(f) for f in feeds))
