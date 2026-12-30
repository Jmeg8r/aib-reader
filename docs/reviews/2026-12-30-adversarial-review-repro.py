"""Reproductions for the aib-reader adversarial review. Temp DB + temp YAML only."""
from __future__ import annotations

import asyncio
import os
import sqlite3
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

tmp = Path(tempfile.mkdtemp(prefix="aibrev-"))
os.environ["AIB_READER_DB_PATH"] = str(tmp / "store.db")
os.environ["AIB_READER_FEEDS_CONFIG"] = str(tmp / "feeds.yaml")
os.environ["AIB_READER_LOG_LEVEL"] = "ERROR"
# WHY: the fixtures are dated up to 30 hours back. An inherited horizon of 0 or 1 day
# would drop them on the first fetch and change what sections G and J show.
os.environ["AIB_READER_FIRST_FETCH_HORIZON_DAYS"] = "14"
os.environ["AIB_READER_FETCH_CONCURRENCY"] = "4"
os.environ["AIB_READER_FETCH_TIMEOUT"] = "5"
os.environ["AIB_READER_USER_AGENT"] = "aib-reader-repro"

import httpx  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from aib_reader import api  # noqa: E402
from aib_reader.dedup import is_same_story, title_similarity  # noqa: E402
from aib_reader.fetcher import HttpxFetcher  # noqa: E402
from aib_reader.models import Feed  # noqa: E402
from aib_reader.opml import load_feeds_yaml  # noqa: E402

NOW = datetime.now(UTC)
STAMP = (NOW - timedelta(hours=1)).strftime("%a, %d %b %Y %H:%M:%S GMT")


def rss(entries: list[tuple[str, str, str]]) -> bytes:
    body = "".join(
        f"<item><title>{t}</title><link>{link}</link><guid>{g}</guid><pubDate>{STAMP}</pubDate></item>"
        for t, link, g in entries
    )
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{body}</channel></rss>'.encode()


def section(name: str) -> None:
    print(f"\n=== {name}")


def reset() -> None:
    for p in tmp.iterdir():
        p.unlink()


def install(route: Callable[[httpx.Request], httpx.Response]) -> None:
    transport = httpx.MockTransport(route)
    orig = HttpxFetcher.__init__

    def patched(self: HttpxFetcher, **kw: object) -> None:
        kw["transport"] = transport
        orig(self, **kw)

    api.HttpxFetcher = type("F", (HttpxFetcher,), {"__init__": patched})


def write_yaml(text: str) -> None:
    (tmp / "feeds.yaml").write_text(text)


section("A fuzzy dedup: token_set_ratio subset match")
for a, b in [
    ("D-Day", "My Parents and D-Day"),
    ("ALAS-2025-1983 (important): kernel", "ALAS-2025-1977 (important): kernel"),
    ("OpenAI", "OpenAI sued over training data"),
    ("OpenAI releases GPT-6", "OpenAI releases GPT-6"),  # control: true dup
    ("OpenAI releases GPT-6", "Rust 2.0 ships"),  # control: unrelated
]:
    print(f"{title_similarity(a, b):6.1f} same={is_same_story(a, b)}  {a!r} vs {b!r}")

section("B entries sharing a link (fragment only differs) collapse to one item")
reset()
write_yaml("feeds:\n- url: https://log.example.com/feed\n  categories: [dev]\n")
install(lambda r: httpx.Response(200, content=rss([
    ("Release 1.0 notes", "https://log.example.com/changelog#v1-0", "guid-1"),
    ("Security hotfix 1.0.1", "https://log.example.com/changelog#v1-0-1", "guid-2"),
    ("Big rewrite 2.0", "https://log.example.com/changelog#v2-0", "guid-3"),
])))
print("poll:", api.poll_feeds())
print("stored titles:", [i.title for i in api.fetch_recent_items(since="7d")], "(feed had 3 entries, 3 distinct guids)")

section("C a 304 clears the stored ETag / Last-Modified")
reset()
write_yaml("feeds:\n- url: https://etag.example.com/feed\n  categories: [dev]\n")
seen: list[str | None] = []


def etag_route(r: httpx.Request) -> httpx.Response:
    seen.append(r.headers.get("If-None-Match"))
    if r.headers.get("If-None-Match") == '"v1"':
        return httpx.Response(304)
    return httpx.Response(200, headers={"ETag": '"v1"'}, content=rss([("A post", "https://etag.example.com/a", "g")]))


install(etag_route)
for n in range(1, 5):
    api.poll_feeds()
    print(f"poll {n}: sent If-None-Match={seen[-1]!r}  stored etag after={api.list_feeds()[0].etag!r}")

section("D one malformed feed URL aborts the whole batch")
reset()
feeds = [
    Feed(id="bad", url="https://exa mple.com:99999/feed"),
    Feed(id="good", url="https://good.example.com/feed"),
]
f = HttpxFetcher(user_agent="t", timeout=5, concurrency=2,
                 transport=httpx.MockTransport(lambda r: httpx.Response(200, content=rss([("ok", "https://good.example.com/1", "g")]))))
for url in ["https://exa mple.com:99999/feed", "http://[::1/feed", "https://example.com:port/feed", "ht!tp://x"]:
    try:
        res = asyncio.run(f.fetch_many([Feed(id="bad", url=url), feeds[1]]))
        print(f"{url!r}: isolated ok -> {[(x.feed_id, x.ok, x.error) for x in res]}")
    except (httpx.InvalidURL, ValueError) as exc:
        print(f"{url!r}: ESCAPED fetch_many -> {type(exc).__module__}.{type(exc).__name__}: {exc}")

section("D2 same through the public API: add_feed accepts it, poll_feeds then raises")
reset()
install(lambda r: httpx.Response(200, content=rss([("ok", "https://good.example.com/1", "g")])))
api.add_feed("https://good.example.com/feed", category="dev")
api.add_feed("http://[::1/feed", category="dev")
try:
    print("poll:", api.poll_feeds())
except (httpx.InvalidURL, ValueError) as exc:
    print(f"poll_feeds raised {type(exc).__name__}: {exc}")
    print("items stored from the good feed:", len(api.fetch_recent_items(since="7d")))

section("E removing a feed from feeds.yaml by hand does not stop it being polled")
reset()
hits: list[str] = []


def count_route(r: httpx.Request) -> httpx.Response:
    hits.append(r.url.host)
    return httpx.Response(200, content=rss([(f"post from {r.url.host}", f"https://{r.url.host}/1", r.url.host)]))


install(count_route)
write_yaml("feeds:\n- url: https://keep.example.com/feed\n  categories: [dev]\n- url: https://gone.example.com/feed\n  categories: [dev]\n")
api.poll_feeds()
write_yaml("feeds:\n- url: https://keep.example.com/feed\n  categories: [dev]\n")
hits.clear()
print("poll after hand-removal:", api.poll_feeds(), "hosts fetched:", sorted(hits))
print("list_feeds:", [(x.url, x.active) for x in api.list_feeds()])

section("F hand-edited YAML shapes")
for label, text in [
    ("categories as a bare string", "feeds:\n- url: https://a.example.com/feed\n  categories: ai\n"),
    ("feeds: null", "feeds:\n"),
    ("entry is a bare string", "feeds:\n- https://a.example.com/feed\n"),
    ("numeric title", "feeds:\n- url: https://a.example.com/feed\n  title: 2600\n"),
]:
    write_yaml(text)
    try:
        print(f"{label}: {[(x.url, x.title, x.categories) for x in load_feeds_yaml(tmp / 'feeds.yaml')]}")
    except (TypeError, AttributeError, ValidationError) as exc:
        print(f"{label}: RAISED {type(exc).__name__}: {str(exc).splitlines()[0]}")

section("G processed cursors: written, never read; one unknown id fails the batch")
reset()
write_yaml("feeds:\n- url: https://keep.example.com/feed\n  categories: [dev]\n")
install(count_route)
api.poll_feeds()
items = api.fetch_recent_items(since="7d")
print("before mark:", [i.id for i in items])
print("mark_processed wrote:", api.mark_processed([i.id for i in items], consumer="aib-pipeline"))
print("after mark :", [i.id for i in api.fetch_recent_items(since="7d")], "(same consumer asks again)")
try:
    api.mark_processed([items[0].id, "deadbeefdeadbeef"], consumer="other")
except sqlite3.IntegrityError as exc:
    print(f"mixed batch with one unknown id: RAISED {type(exc).__name__}: {exc}")
    with sqlite3.connect(os.environ["AIB_READER_DB_PATH"]) as conn:
        saved = conn.execute("SELECT COUNT(*) FROM processed_items WHERE consumer = 'other'").fetchone()[0]
    print("cursor rows saved for that consumer after the failed batch:", saved)

section("H limit is not validated")
print("fetch_recent_items(limit=-1) rows:", len(api.fetch_recent_items(since="7d", limit=-1)))
print("search_items('%') rows:", len(api.search_items("%")), "| search_items('') rows:", len(api.search_items("")))

section("I same article in two feeds keeps only the first feed's categories")
reset()
write_yaml("feeds:\n- url: https://a.example.com/feed\n  categories: [ai]\n- url: https://b.example.com/feed\n  categories: [security]\n")
install(lambda r: httpx.Response(200, content=rss([("Shared story", "https://news.example.com/story?utm_source=" + r.url.host, r.url.host)])))
print("poll:", api.poll_feeds())
print("category=ai      :", [i.title for i in api.fetch_recent_items(since="7d", category="ai")])
print("category=security:", [i.title for i in api.fetch_recent_items(since="7d", category="security")])

section("J item published before the window but first seen now is invisible to since=24h")
reset()
old = (NOW - timedelta(hours=30)).strftime("%a, %d %b %Y %H:%M:%S GMT")
write_yaml("feeds:\n- url: https://late.example.com/feed\n  categories: [dev]\n")
install(lambda r: httpx.Response(200, content=(
    f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title><item><title>Backdated post</title>'
    f'<link>https://late.example.com/1</link><guid>1</guid><pubDate>{old}</pubDate></item></channel></rss>').encode()))
print("poll:", api.poll_feeds())
print("since=24h:", [i.title for i in api.fetch_recent_items(since="24h")], "| since=7d:", [i.title for i in api.fetch_recent_items(since="7d")])

section("K default feeds config path is relative to the working directory")
os.environ.pop("AIB_READER_FEEDS_CONFIG")
from aib_reader.config import load_config  # noqa: E402

print("feeds_config:", load_config().feeds_config, "absolute:", load_config().feeds_config.is_absolute())
