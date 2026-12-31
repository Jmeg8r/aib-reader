"""Tests for HttpxFetcher: date parsing, per-feed isolation, conditional GET.

All network is faked via httpx.MockTransport — no real requests."""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest

from aib_reader.fetcher import HttpxFetcher, normalize_feed_url
from aib_reader.models import Feed

FIXTURES = Path(__file__).parent / "fixtures" / "feeds"


def _fetcher(handler) -> HttpxFetcher:
    return HttpxFetcher(
        user_agent="test/1.0",
        timeout=5.0,
        concurrency=4,
        transport=httpx.MockTransport(handler),
    )


def _serve(path: Path, *, status=200, headers=None):
    body = path.read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, content=body, headers=headers or {})

    return handler


@pytest.mark.asyncio
async def test_fetch_clean_feed_parses_items_and_dates():
    fetcher = _fetcher(_serve(FIXTURES / "clean.xml"))
    result = await fetcher.fetch_feed(Feed(id="f1", url="https://clean.example.com/rss"))
    assert result.ok
    assert len(result.items) == 2
    first = result.items[0]
    assert first.title == "Anthropic ships Claude 5"
    assert first.published_at is not None and first.published_at.tzinfo is not None
    # tracking param stripped in canonical_url
    assert "utm_source" not in (first.canonical_url or "")


@pytest.mark.asyncio
async def test_undated_entries_get_null_published(caplog):
    fetcher = _fetcher(_serve(FIXTURES / "ugly_nodate.xml"))
    result = await fetcher.fetch_feed(Feed(id="f1", url="https://ugly.example.com/rss"))
    assert result.ok and len(result.items) == 2
    assert all(it.published_at is None for it in result.items)
    # The entry with no link falls back to its guid for identity.
    guid_item = next(it for it in result.items if it.url is None)
    assert guid_item.id  # still addressable


@pytest.mark.asyncio
async def test_http_error_is_isolated_not_raised():
    fetcher = _fetcher(_serve(FIXTURES / "clean.xml", status=404))
    result = await fetcher.fetch_feed(Feed(id="f1", url="https://dead.example.com/rss"))
    assert result.ok is False
    assert result.status == 404
    assert "404" in result.error


@pytest.mark.asyncio
async def test_304_not_modified():
    def handler(request: httpx.Request) -> httpx.Response:
        # conditional headers must have been sent
        assert request.headers.get("If-None-Match") == '"etag123"'
        return httpx.Response(304)

    fetcher = _fetcher(handler)
    feed = Feed(id="f1", url="https://e.com/rss", etag='"etag123"')
    result = await fetcher.fetch_feed(feed)
    assert result.ok and result.not_modified and result.status == 304
    assert result.items == []


@pytest.mark.parametrize(
    "raw, expected",
    [
        # Feedly api.reddit.com export forms -> public www.reddit.com RSS.
        ("https://api.reddit.com/subreddit/LLM", "https://www.reddit.com/r/LLM/.rss"),
        (
            "https://api.reddit.com/subreddit/openclaw;top",
            "https://www.reddit.com/r/openclaw/top/.rss?t=day",
        ),
        (
            "https://api.reddit.com/subreddit/homelab;best",
            "https://www.reddit.com/r/homelab/best/.rss",
        ),
        (
            "https://api.reddit.com/search/openclaw;relevance/00000000-0000-0000-0000-000000000000",
            "https://www.reddit.com/search.rss?q=openclaw&sort=relevance",
        ),
        (
            # percent-encoded query must be decoded, not double-encoded.
            "https://api.reddit.com/search/Home%20Assistant;relevance/00000000-0000-0000-0000-000000000000",
            "https://www.reddit.com/search.rss?q=Home+Assistant&sort=relevance",
        ),
        # Already-correct and non-Reddit URLs pass through untouched.
        ("https://www.reddit.com/r/kubernetes/.rss", "https://www.reddit.com/r/kubernetes/.rss"),
        ("https://example.com/feed.xml", "https://example.com/feed.xml"),
    ],
)
def test_normalize_feed_url(raw, expected):
    assert normalize_feed_url(raw) == expected


@pytest.mark.asyncio
async def test_fetch_requests_normalized_reddit_url():
    """The fetcher must GET the rewritten www.reddit.com URL, not api.reddit.com."""
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        return httpx.Response(200, content=(FIXTURES / "clean.xml").read_bytes())

    fetcher = _fetcher(handler)
    # feed.id stays keyed to the original (canonical) yaml URL; only the GET is rewritten.
    feed = Feed(id="reddit-llm", url="https://api.reddit.com/subreddit/LLM")
    result = await fetcher.fetch_feed(feed)
    assert result.ok
    assert seen["url"] == "https://www.reddit.com/r/LLM/.rss"
    assert result.feed_id == "reddit-llm"


@pytest.mark.asyncio
async def test_fetch_many_isolates_one_bad_feed():
    def handler(request: httpx.Request) -> httpx.Response:
        if "bad" in str(request.url):
            return httpx.Response(500)
        return httpx.Response(200, content=(FIXTURES / "clean.xml").read_bytes())

    fetcher = _fetcher(handler)
    feeds = [
        Feed(id="good", url="https://good.example.com/rss"),
        Feed(id="bad", url="https://bad.example.com/rss"),
    ]
    results = {r.feed_id: r for r in await fetcher.fetch_many(feeds)}
    assert results["good"].ok and len(results["good"].items) == 2
    assert results["bad"].ok is False  # the batch survived the bad feed


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_url",
    [
        "http://[::1/feed",  # httpx.InvalidURL (not an httpx.HTTPError)
        "https://example.com:port/feed",  # httpx.InvalidURL
        "ht!tp://x",  # ValueError from the request layer
    ],
)
async def test_malformed_url_is_isolated_in_batch(bad_url):
    fetcher = _fetcher(_serve(FIXTURES / "clean.xml"))
    feeds = [
        Feed(id="bad", url=bad_url),
        Feed(id="good", url="https://good.example.com/rss"),
    ]
    results = {r.feed_id: r for r in await fetcher.fetch_many(feeds)}
    assert len(results) == 2
    assert results["bad"].ok is False
    assert results["bad"].error
    assert results["good"].ok is True
    assert len(results["good"].items) == 2


@pytest.mark.asyncio
async def test_unexpected_error_in_one_feed_is_isolated():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "boom.example.com":
            raise RuntimeError("transport exploded")
        return httpx.Response(200, content=(FIXTURES / "clean.xml").read_bytes())

    fetcher = _fetcher(handler)
    feeds = [
        Feed(id="boom", url="https://boom.example.com/rss"),
        Feed(id="good", url="https://good.example.com/rss"),
    ]
    results = {r.feed_id: r for r in await fetcher.fetch_many(feeds)}
    assert results["boom"].ok is False
    assert "RuntimeError" in results["boom"].error
    assert results["good"].ok is True
    assert len(results["good"].items) == 2


@pytest.mark.asyncio
async def test_304_keeps_validators():
    fetcher = _fetcher(lambda request: httpx.Response(304))
    feed = Feed(
        id="f1",
        url="https://e.com/rss",
        etag='"etag123"',
        modified="Wed, 03 Jun 2026 10:00:00 GMT",
    )
    result = await fetcher.fetch_feed(feed)
    assert result.not_modified
    assert result.etag == '"etag123"'
    assert result.modified == "Wed, 03 Jun 2026 10:00:00 GMT"


@pytest.mark.asyncio
async def test_304_prefers_validators_sent_with_the_304():
    fetcher = _fetcher(lambda request: httpx.Response(304, headers={"ETag": '"new"'}))
    feed = Feed(
        id="f1",
        url="https://e.com/rss",
        etag='"old"',
        modified="Wed, 03 Jun 2026 10:00:00 GMT",
    )
    result = await fetcher.fetch_feed(feed)
    assert result.etag == '"new"'
    # The 304 sent no Last-Modified, so the stored one is kept.
    assert result.modified == "Wed, 03 Jun 2026 10:00:00 GMT"


_LOGIN = b"<html><head><title>Log in</title></head><body>Subscription required</body></html>"
_SITEMAP = b'<?xml version="1.0"?><urlset><url><loc>https://example.com/</loc></url></urlset>'
_ATOM = b'xmlns:atom="http://www.w3.org/2005/Atom"'
_LOGIN_NAMING_ATOM = b"<html " + _ATOM + b"><body>Log in</body></html>"
_SITEMAP_NAMING_ATOM = b"<!-- <rss> --><urlset " + _ATOM + b"><url/></urlset>"
_RDF_DATA = b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"/>'
_RDF_CHANNEL = _RDF_DATA.replace(b"/>", b'><tv:channel xmlns:tv="urn:tv"/></rdf:RDF>')
_RDF_CHANNEL_NAMING_ATOM = _RDF_CHANNEL.replace(b"<rdf:RDF ", b"<rdf:RDF " + _ATOM + b" ")
_INVENTORY = b'<rss xmlns="urn:inventory"><channel>status</channel></rss>'
_NESTED = b"<rss><error><channel>support</channel></error></rss>"
_BLANK_LINK = b'<error><entry><link href=" "/></entry></error>'
_LINKED_LOGIN = b'<html><head><link rel="alternate" href="/login"/></head><body>x</body></html>'
_STYLED_LOGIN = b"<html " + _ATOM + b'><head><link rel="stylesheet" href="/a.css"/></head></html>'
_BLANK_SELF = b'<feed xmlns="http://www.w3.org/2005/Atom"><link rel="self" href=" "/></feed>'
_TITLED_CHANNEL = b"<channel><title>Support</title></channel>"
_SELF_LINKED_LOGIN = b'<html><head><link rel="self" href="/login"/></head></html>'
# Extensions that share a name with a field feedparser fills in itself.
_ODD_FIELDS = [
    b'<rss version="2.0"><channel><title>News</title>' + extra + b"</channel></rss>"
    for extra in (
        b'<links xmlns="urn:x" count="0"/>', b'<links xmlns="urn:x">two</links>',
        b'<link xmlns="urn:x" count="0"/>',
    )
]
_ODD_LINKS_ONLY = (
    b'<rss version="2.0"><channel><links xmlns="urn:x" count="0"/></channel></rss>'
)
_TWO_ALTERNATES = (
    b'<feed xmlns="http://www.w3.org/2005/Atom"><title/>'
    b'<link rel="alternate" hreflang="en" href="https://example.com/news"/>'
    b'<link rel="alternate" hreflang="fr" href=""/></feed>'
)
_CUT_OFF_RSS = b'<rss version="2.0"><channel><title>News</title>'
# feedparser opens a file when it is given a name in place of a document.
_FILE_NAME = str(FIXTURES / "clean.xml").encode()
_SELF_LINKED_ATOM = (
    b'<feed xmlns="http://www.w3.org/2005/Atom"><title/>'
    b'<link rel="self" href="https://example.com/news"/><link rel="alternate" href=""/></feed>'
)
_OTHER_FEED = b'<x:feed xmlns:x="urn:catalog"/>'
_CATALOG = b'<feed xmlns="urn:catalog"><error>Login required</error></feed>'
_BARE_FEED = b"<feed><error>Login required</error></feed>"
_RSS_ERROR = b"<rss><error>Access denied</error></rss>"
_BLANK_ENTRY = b"<error><entry><code>403</code></entry></error>"
_EMPTY_ATOM_03 = b'<feed version="0.3" xmlns="http://purl.org/atom/ns#"><title>Quiet</title></feed>'
_STYLED = b'\n<?xml-stylesheet type="text/css" href="a.css" media="(width > 600px)"?>\n'
_EMPTY_RDF = (
    b'<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
    b'xmlns="http://purl.org/rss/1.0/"><channel><title>Quiet</title></channel></rdf:RDF>'
)
_EMPTY_RSS = b'<rss version="2.0"><channel><title>Quiet</title></channel></rss>'
_EMPTY_ATOM = b'<feed xmlns="http://www.w3.org/2005/Atom"><title>Quiet</title></feed>'


@pytest.mark.parametrize("body", [
    _LOGIN, _SITEMAP, _LOGIN_NAMING_ATOM, _SITEMAP_NAMING_ATOM, _RDF_DATA, _RDF_CHANNEL,
    _OTHER_FEED,
    _CATALOG, _BARE_FEED, _RSS_ERROR, _BLANK_ENTRY,
    _RDF_CHANNEL_NAMING_ATOM, _INVENTORY, _NESTED, _BLANK_LINK, _LINKED_LOGIN,
    _CUT_OFF_RSS, _FILE_NAME, _STYLED_LOGIN, _BLANK_SELF, _TITLED_CHANNEL,
    _SELF_LINKED_LOGIN, _ODD_LINKS_ONLY,
    b"", b"Service unavailable",
])
async def test_a_page_that_is_not_a_feed_is_a_failed_feed(
    body: bytes, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("aib_reader.fetcher.log.parent.propagate", True)
    headers = {"ETag": "x", "Last-Modified": "Wed, 03 Jun 2026 08:00:00 GMT"}
    fetcher = _fetcher(lambda r: httpx.Response(200, content=body, headers=headers))
    url = "https://example.com/rss?key=SECRET"
    result = await fetcher.fetch_feed(Feed(id="feed-7", url=url, title=url))
    assert (result.ok, result.items, result.etag, result.modified) == (False, [], None, None)
    assert result.error
    assert "feed feed-7: " in caplog.text
    assert "SECRET" not in caplog.text


@pytest.mark.parametrize("body", [
    _EMPTY_RSS, _EMPTY_ATOM, _EMPTY_ATOM_03, _EMPTY_RDF, _SELF_LINKED_ATOM,
    _TWO_ALTERNATES, *_ODD_FIELDS,
    b"\n<!-- a note -->" + _EMPTY_RSS, _STYLED + _EMPTY_RSS,
    ('<?xml version="1.0" encoding="utf-16"?>' + _EMPTY_RSS.decode()).encode("utf-16"),
    b'<?xml version="1.0" encoding="shift_jis"?>' + _EMPTY_RSS,
    b'\xef\xbb\xbf<?xml version="1.0" encoding="ISO-8859-1"?>' + _EMPTY_RSS,
    b'<rss version="2.0"><channel><link>https://example.com/</link></channel></rss>',
])
async def test_a_real_feed_with_no_entries_is_still_read(body: bytes) -> None:
    fetcher = _fetcher(lambda r: httpx.Response(200, content=body, headers={"ETag": "x"}))
    result = await fetcher.fetch_feed(Feed(id="f", url="https://example.com/rss"))
    assert (result.ok, result.items, result.etag) == (True, [], "x")


class _Trickle(httpx.AsyncByteStream):
    """A body that keeps arriving, so no single read times out."""

    def __init__(self, pieces: int = 200, events: list[str] | None = None) -> None:
        self.pieces = pieces
        self.events = events if events is not None else []

    async def aclose(self) -> None:
        self.events.append("slow closed")

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for _ in range(self.pieces):
            await asyncio.sleep(0.05)
            yield b" "
        yield _EMPTY_RSS


@pytest.mark.parametrize(("limit", "read_timeout"), [(1.0, 0.05), (0.05, 1.0)])
async def test_a_slow_feed_has_the_longer_of_the_two_limits(
    monkeypatch: pytest.MonkeyPatch, limit: float, read_timeout: float
) -> None:
    monkeypatch.setattr("aib_reader.fetcher.FEED_DEADLINE_SECONDS", limit)
    transport = httpx.MockTransport(lambda r: httpx.Response(200, stream=_Trickle(pieces=4)))
    fetcher = HttpxFetcher(
        user_agent="test/1.0", timeout=read_timeout, concurrency=1, transport=transport
    )
    result = await fetcher.fetch_feed(Feed(id="f", url="https://example.com/rss"))
    assert result.ok, result.error


@pytest.mark.parametrize(("limit", "read_timeout"), [(0.3, 0.2), (0.2, 0.3)])
async def test_a_feed_that_never_finishes_is_stopped_and_the_others_are_read(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
    limit: float, read_timeout: float,
) -> None:
    monkeypatch.setattr("aib_reader.fetcher.log.parent.propagate", True)
    events: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "slow.example.com":
            return httpx.Response(200, stream=_Trickle(events=events))
        events.append("good asked")
        return httpx.Response(200, content=(FIXTURES / "clean.xml").read_bytes())

    monkeypatch.setattr("aib_reader.fetcher.FEED_DEADLINE_SECONDS", limit)
    delays: list[float | None] = []
    real_timeout = asyncio.timeout
    monkeypatch.setattr(
        "aib_reader.fetcher.asyncio.timeout", lambda d: delays.append(d) or real_timeout(d)
    )
    # One at a time: the healthy feed can start only when the stopped one has let go.
    fetcher = HttpxFetcher(
        user_agent="test/1.0", timeout=read_timeout, concurrency=1,
        transport=httpx.MockTransport(handler),
    )
    started = time.monotonic()
    batch = fetcher.fetch_many([
        Feed(id="slow", url="https://slow.example.com/rss?key=SECRET", title="https://SECRET/"),
        Feed(id="good", url="https://good.example.com/rss"),
    ])
    results = {r.feed_id: r for r in await asyncio.wait_for(batch, 5)}
    assert time.monotonic() - started < 3
    assert results["slow"].ok is False
    assert "within 0.3 seconds" in results["slow"].error
    assert "feed slow: " in caplog.text
    assert "SECRET" not in caplog.text
    assert events == ["slow closed", "good asked"]
    assert (results["good"].ok, len(results["good"].items)) == (True, 2)
    assert delays == [0.3, 0.3]


@pytest.mark.parametrize("batch", [True, False])
async def test_stopping_the_whole_refresh_is_passed_on(batch: bool) -> None:
    events: list[str] = []
    fetcher = _fetcher(lambda r: httpx.Response(200, stream=_Trickle(events=events)))
    feed = Feed(id="f", url="https://example.com/rss")
    task = asyncio.create_task(fetcher.fetch_many([feed]) if batch else fetcher.fetch_feed(feed))
    await asyncio.sleep(0.1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert events == ["slow closed"]


def test_a_feed_gets_a_minute_or_its_longer_read_timeout() -> None:
    from aib_reader import fetcher

    def _limit(timeout: float) -> float:
        return HttpxFetcher(user_agent="t", timeout=timeout, concurrency=1).deadline

    assert fetcher.FEED_DEADLINE_SECONDS == 60
    assert (_limit(20.0), _limit(90.0)) == (60, 90)


async def test_a_late_answer_is_kept_when_it_beats_the_cancellation(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        time.sleep(0.1)  # keeps the event loop busy past the limit, so nothing can be cancelled
        return httpx.Response(200, content=_EMPTY_RSS)

    monkeypatch.setattr("aib_reader.fetcher.FEED_DEADLINE_SECONDS", 0.05)
    fetcher = HttpxFetcher(
        user_agent="test/1.0", timeout=0.05, concurrency=1, transport=httpx.MockTransport(handler)
    )
    assert (await fetcher.fetch_feed(Feed(id="f", url="https://example.com/rss"))).ok


async def test_one_story_is_enough_among_blank_entries() -> None:
    body = b"<channel><item/><item><title>News</title></item></channel>"
    result = await _fetcher(lambda r: httpx.Response(200, content=body)).fetch_feed(
        Feed(id="f", url="https://example.com/rss")
    )
    assert result.ok, result.error


@pytest.mark.parametrize("end", [b"</channel>", b""])  # without it, the XML is malformed
@pytest.mark.parametrize(("story", "field", "value"), [
    (b"<title>A</title>", "title", "A"),
    (b"<link>https://example.com/a</link>", "url", "https://example.com/a"),
    (b'<guid isPermaLink="false">a-1</guid>', "guid", "a-1"),
    (b"<description>B</description>", "summary", "B"),
])
async def test_stories_are_kept_when_the_page_names_no_format(
    end: bytes, story: bytes, field: str, value: str
) -> None:
    item = b"<item>" + story + b"</item>"
    body = b"<channel>" + item + end
    result = await _fetcher(lambda r: httpx.Response(200, content=body)).fetch_feed(
        Feed(id="f", url="https://example.com/rss")
    )
    assert (result.ok, [getattr(i, field) for i in result.items]) == (True, [value])


async def test_a_field_that_is_not_text_costs_one_field_not_the_feed() -> None:
    body = (
        b'<rss version="2.0"><channel><title>News</title><item><title>A</title>'
        b'<summary xmlns="urn:x" count="0"/></item><item><title>B</title></item></channel></rss>'
    )
    result = await _fetcher(lambda r: httpx.Response(200, content=body)).fetch_feed(
        Feed(id="f", url="https://example.com/rss")
    )
    assert (result.ok, [(i.title, i.summary) for i in result.items]) == (
        True, [("A", None), ("B", None)]
    )
