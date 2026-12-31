"""Tests for HttpxFetcher: date parsing, per-feed isolation, conditional GET.

All network is faked via httpx.MockTransport — no real requests."""

from __future__ import annotations

import asyncio
import itertools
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
async def test_unexpected_error_in_one_feed_is_isolated(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("aib_reader.fetcher.log.parent.propagate", True)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "boom.example.com":
            raise RuntimeError("transport exploded")
        return httpx.Response(200, content=(FIXTURES / "clean.xml").read_bytes())

    fetcher = _fetcher(handler)
    feeds = [
        Feed(id="boom", url="https://boom.example.com/rss?key=SECRET"),
        Feed(id="good", url="https://good.example.com/rss"),
    ]
    results = {r.feed_id: r for r in await fetcher.fetch_many(feeds)}
    assert results["boom"].ok is False
    assert "RuntimeError" in results["boom"].error
    assert "feed boom" in caplog.text
    assert "SECRET" not in caplog.text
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
# An extension that shares its name with a field feedparser fills in itself.
_ODD_LINKS = [
    b'<rss version="2.0"><channel><title>News</title>' + links + b"</channel></rss>"
    for links in (b'<links xmlns="urn:x" count="0"/>', b'<links xmlns="urn:x">two</links>')
]
_PIECE_SECONDS = 0.04  # below every read timeout used here, so no single read is late
_ODD_LINKS_ONLY = (
    b'<rss version="2.0"><channel><links xmlns="urn:x" count="0"/></channel></rss>'
)
_PLAIN_LINK_AND_ODD_LINKS = _ODD_LINKS_ONLY.replace(
    b"<channel>", b"<channel><link>https://example.com/</link>"
)
_TWO_ALTERNATES = (
    b'<feed xmlns="http://www.w3.org/2005/Atom"><title/>'
    b'<link rel="alternate" hreflang="en" href="https://example.com/news"/>'
    b'<link rel="alternate" hreflang="fr" href=""/></feed>'
)
_ATOM_WITH_ID = b'<feed xmlns="http://www.w3.org/2005/Atom"><id>urn:example:news</id><link href=""/></feed>'
_ATOM_WITH_WEB_ID = _ATOM_WITH_ID.replace(b"urn:example:news", b"https://example.com/news")
_RSS_BLANK_ENTRY = b'<rss version="2.0"><channel><item/></channel></rss>'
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
    _SELF_LINKED_LOGIN, _ODD_LINKS_ONLY, _RSS_BLANK_ENTRY,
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
    _TWO_ALTERNATES, *_ODD_LINKS, _ATOM_WITH_ID, _ATOM_WITH_WEB_ID,
    _PLAIN_LINK_AND_ODD_LINKS,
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


# Elements that can leave feedparser's title, link and links as text, a mapping, a list or nothing.
_ODD_PARTS = [
    b"<title/>", b'<links xmlns="urn:x" count="0"/>', b'<links xmlns="urn:x">two</links>',
    b'<link xmlns="urn:x" count="0"/>', b'<link rel="stylesheet" href="/a.css"/>',
]
_OWN_PARTS = [
    b"<title>News</title>", b"<id>urn:example:news</id>",
    b'<link rel="self" href="https://example.com/news"/>',
    b'<link rel="alternate" href="https://example.com/"/>',
]


@pytest.mark.parametrize("own", [*_OWN_PARTS, b""])
async def test_odd_elements_in_any_order_never_break_the_check(own: bytes) -> None:
    """With a title or an id the feed is read, and with a link when feedparser keeps it."""
    bodies: list[bytes] = []
    fetcher = _fetcher(lambda r: httpx.Response(200, content=bodies[-1]))
    wrong = []
    for odd in itertools.permutations(_ODD_PARTS, 3):
        for place in range(4):
            inside = b"".join([*odd[:place], own, *odd[place:]])
            bodies.append(b'<feed xmlns="http://www.w3.org/2005/Atom">' + inside + b"</feed>")
            result = await fetcher.fetch_feed(Feed(id="f", url="https://example.com/rss"))
            if own.startswith(b"<link ") and any(part.startswith(b"<links") for part in odd):
                continue  # either answer: feedparser can lose the link, a limit the plan states
            if result.ok is not bool(own):
                wrong.append(inside)
    assert wrong == []
    assert len(bodies) == 240


class _Trickle(httpx.AsyncByteStream):
    """A body that keeps arriving, so no single read times out."""

    def __init__(self, pieces: int = 200, events: list[str] | None = None) -> None:
        self.pieces = pieces
        self.events = events if events is not None else []

    async def aclose(self) -> None:
        self.events.append("slow closed")

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for _ in range(self.pieces):
            await asyncio.sleep(_PIECE_SECONDS)
            yield b" "
        yield _EMPTY_RSS


@pytest.mark.parametrize(("limit", "read_timeout"), [(1.0, 0.1), (0.1, 1.0)])
async def test_a_slow_feed_has_the_longer_of_the_two_limits(
    monkeypatch: pytest.MonkeyPatch, limit: float, read_timeout: float
) -> None:
    monkeypatch.setattr("aib_reader.fetcher.FEED_DEADLINE_SECONDS", limit)
    asked: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.extensions["timeout"]["read"])
        return httpx.Response(200, stream=_Trickle(pieces=5))

    transport = httpx.MockTransport(handler)
    fetcher = HttpxFetcher(
        user_agent="test/1.0", timeout=read_timeout, concurrency=1, transport=transport
    )
    result = await fetcher.fetch_feed(Feed(id="f", url="https://example.com/rss"))
    assert result.ok, result.error
    assert asked == [read_timeout]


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


@pytest.mark.parametrize("body", [
    b"<channel><item/><item><title>News</title></item></channel>",
    b"<channel><item><title>News</title></item><item/></channel>",
])
async def test_one_story_is_enough_among_blank_entries(body: bytes) -> None:
    result = await _fetcher(lambda r: httpx.Response(200, content=body)).fetch_feed(
        Feed(id="f", url="https://example.com/rss")
    )
    assert result.ok, result.error
    assert "News" in [item.title for item in result.items]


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


@pytest.mark.parametrize("fetch_all", [True, False])
@pytest.mark.parametrize(("link", "url"), [
    (b'<link rel="alternate" href="https://example.com/a"/>', "https://example.com/a"),
    (b"<link>https://example.com/a</link>", None),  # feedparser drops this address
    (b'<link rel="self" href="https://example.com/a.xml"/>', None),
    (b'<link xmlns="urn:x" count="0"/>', None),
])
async def test_an_odd_links_element_in_one_story_costs_no_story(
    link: bytes, url: str | None, fetch_all: bool
) -> None:
    """After such an element, feedparser gives the story's link as a mapping, or loses it."""
    odd = b'<item><title>A</title><links xmlns="urn:x" count="0"/>' + link + b"</item>"
    body = b"<channel>" + odd + b"<item><title>B</title></item></channel>"
    fetcher = _fetcher(lambda r: httpx.Response(200, content=body))
    feed = Feed(id="f", url="https://example.com/rss")
    result = (await fetcher.fetch_many([feed]))[0] if fetch_all else await fetcher.fetch_feed(feed)
    assert result.ok, result.error
    assert [(item.title, item.url) for item in result.items] == [("A", url), ("B", None)]


# What a story can hold where its link goes, and the address feedparser reads from each:
# an address as text, a blank link, an address in an attribute, a link to the feed file, an
# element called links, and an attached file. The last three leave the story's link alone.
_STORY_LINKS = {
    b"<link>https://example.org/a</link>": "https://example.org/a",
    b"<link/>": "",
    b'<link rel="alternate" href="https://example.org/h"/>': "https://example.org/h",
    b'<link rel="self" href="https://example.org/s.xml"/>': None,
    b'<links xmlns="urn:x" count="0"/>': None,
    b'<a:link xmlns:a="http://www.w3.org/2005/Atom" rel="enclosure" href="https://example.org/e.mp3"/>':
        None,
}


async def test_a_story_with_a_page_link_is_a_story_in_every_order() -> None:
    """A blank link after a good one empties feedparser's link. The page is still a feed, and
    the story is read as it was before: with the address feedparser gives it, or none."""
    wrong: list[tuple[bytes, object]] = []
    checked = 0
    for count in (1, 2, 3):
        for parts in itertools.permutations(_STORY_LINKS, count):
            body = b"<channel><item>" + b"".join(parts) + b"</item></channel>"
            fetcher = _fetcher(lambda r, body=body: httpx.Response(200, content=body))
            result = await fetcher.fetch_feed(Feed(id="f", url="https://example.com/rss"))
            checked += 1
            if any(part.startswith(b"<links") for part in parts):
                continue  # feedparser loses links after this element; the test above covers it
            given = [_STORY_LINKS[part] for part in parts if _STORY_LINKS[part] is not None]
            found = (result.ok, [item.url for item in result.items] if result.ok else None)
            if found != ((True, [given[-1] or None]) if any(given) else (False, None)):
                wrong.append((body, found))
    assert checked == 156
    assert wrong == []


_COMMENTS = b'<a:link rel="alternate" type="application/rss+xml" href="https://n.example/c.xml"/>'


@pytest.mark.parametrize(("links", "urls"), [
    (b"<link>https://n.example/%s</link>" + _COMMENTS + b"<link/>", [None, None]),
    (b"<link>https://n.example/%s</link>" + _COMMENTS, ["https://n.example/A", "https://n.example/B"]),
])
async def test_a_shared_comments_feed_never_becomes_the_address(
    links: bytes, urls: list[str | None]
) -> None:
    """Two stories that both name one comments feed stay two stories."""
    body = b'<rss version="2.0" xmlns:a="http://www.w3.org/2005/Atom"><channel><title>S</title>'
    for name in (b"A", b"B"):
        body += b"<item><title>" + name + b"</title>" + links.replace(b"%s", name) + b"</item>"
    fetcher = _fetcher(lambda r: httpx.Response(200, content=body + b"</channel></rss>"))
    result = await fetcher.fetch_feed(Feed(id="f", url="https://example.com/rss"))
    assert [item.url for item in result.items] == urls
    assert len({item.id for item in result.items}) == 2


async def test_a_story_whose_link_was_hidden_keeps_the_id_it_had() -> None:
    """The id comes from the guid, as it did before this check, so the story is not sent twice."""
    story = b'<item><title>A</title><guid isPermaLink="false">g1</guid>%s</item>'
    ids = []
    for link in (b"<link>https://n.example/a</link><link/>", b""):
        body = b'<rss version="2.0"><channel><title>S</title>' + story.replace(b"%s", link)
        fetcher = _fetcher(lambda r, body=body: httpx.Response(200, content=body + b"</channel></rss>"))
        result = await fetcher.fetch_feed(Feed(id="f", url="https://example.com/rss"))
        ids.append([(item.id, item.url) for item in result.items])
    assert ids[0] == ids[1] == [("711430f6164e9380", None)]


_NOT_PAGES = ["application/rss+xml", "application/json", "image/png"]


@pytest.mark.parametrize("kind", _NOT_PAGES)
async def test_a_link_to_something_else_after_a_links_element_is_no_address(kind: str) -> None:
    """After a <links> element feedparser hands over the next link whole, whatever it leads to."""
    link = f'<a:link rel="alternate" type="{kind}" href="https://n.example/c.xml"/>'.encode()
    body = b'<rss version="2.0" xmlns:a="http://www.w3.org/2005/Atom"><channel><title>S</title>'
    for name in (b"A", b"B"):
        body += b"<item><title>" + name + b'</title><links xmlns="urn:x" count="0"/>' + link
        body += b"</item>"
    fetcher = _fetcher(lambda r: httpx.Response(200, content=body + b"</channel></rss>"))
    result = await fetcher.fetch_feed(Feed(id="f", url="https://example.com/rss"))
    assert [item.url for item in result.items] == [None, None]
    assert len({item.id for item in result.items}) == 2


@pytest.mark.parametrize(("kind", "ok"), [
    *[(kind, False) for kind in _NOT_PAGES],
    ("text/html", True), ("application/xhtml+xml", True), ("XHTML", True), (None, True),
])
async def test_only_a_link_to_a_page_makes_a_story(kind: str | None, ok: bool) -> None:
    typed = f' type="{kind}"' if kind else ""
    link = f'<link rel="alternate"{typed} href="https://n.example/a"/><link/>'.encode()
    body = b"<catalog><entry>" + link + b"</entry></catalog>"
    fetcher = _fetcher(lambda r: httpx.Response(200, content=body))
    result = await fetcher.fetch_feed(Feed(id="f", url="https://example.com/rss"))
    assert result.ok is ok
