"""Tests for the deterministic dedup helpers."""

from __future__ import annotations

import pytest

from aib_reader.dedup import (
    FUZZY_TITLE_THRESHOLD,
    canonical_url,
    content_hash,
    is_same_story,
    title_similarity,
)


def test_canonical_url_strips_tracking_and_www():
    a = "https://www.example.com/post/?utm_source=feedly&utm_medium=rss&id=42"
    b = "http://example.com/post?id=42"
    # tracking stripped, www stripped, but scheme differs -> still not identical;
    # canonicalization keeps scheme, so compare the tracking-stripped forms:
    assert canonical_url(a) == "https://example.com/post?id=42"
    assert canonical_url(b) == "http://example.com/post?id=42"


def test_canonical_url_same_article_across_feeds_matches():
    a = "https://example.com/2026/06/02/big-news/?utm_campaign=x&ref=twitter"
    b = "https://example.com/2026/06/02/big-news"
    assert canonical_url(a) == canonical_url(b)


def test_canonical_url_sorts_query_and_drops_fragment():
    assert canonical_url("https://e.com/p?b=2&a=1#section") == "https://e.com/p?a=1&b=2"


def test_canonical_url_trailing_slash_normalized():
    assert canonical_url("https://e.com/path/") == canonical_url("https://e.com/path")


def test_canonical_url_empty_and_garbage_total():
    assert canonical_url("") == ""
    assert canonical_url("not a url") == "not a url"


def test_content_hash_stable_and_case_insensitive():
    h1 = content_hash("Hello World", "A summary.")
    h2 = content_hash("hello world", "a summary.")
    assert h1 == h2
    assert content_hash("x", None) != content_hash("y", None)


def test_title_similarity_and_same_story():
    # Reordered/near-synonym titles score high (token_sort_ratio handles word order).
    assert title_similarity("OpenAI launches GPT-6", "GPT-6 launched by OpenAI") >= 80
    assert is_same_story("Anthropic ships Claude 5", "Anthropic ships Claude 5 today")
    assert not is_same_story("Anthropic ships Claude 5", "Weather forecast for Tuesday")


@pytest.mark.parametrize("a,b", [(None, "x"), ("x", None), (None, None)])
def test_title_similarity_handles_none(a, b):
    assert title_similarity(a, b) == 0.0


def test_canonical_url_does_not_raise_on_unparseable_port():
    # urlsplit accepts this; reading .port is what raises ValueError.
    assert canonical_url("https://example.com:port/feed") == "https://example.com:port/feed"


@pytest.mark.parametrize("a,b", [
    ("D-Day", "My Parents and D-Day"),
    ("Muse Spark 1.3", "[AINews] Muse Spark 1.3 matches GPT-5.6-Sol, confirming a new lab"),
])
def test_extra_words_make_a_different_story(a: str, b: str):
    """A short title inside a much longer one. One extra word can still match (see above)."""
    assert not is_same_story(a, b)
    assert not is_same_story(b, a)


def test_same_story_threshold_is_85():
    # 85.7: just over the limit.
    assert is_same_story("aaaaaa bbbbbbb", "aaaaaa bbbbbcc") is True
    # 84.6: just under the limit.
    assert is_same_story("aaaaaa bbbbbb", "aaaaaa bbbbcc") is False
    assert FUZZY_TITLE_THRESHOLD == 85


@pytest.mark.parametrize("a,b", [
    ("ALAS-2025-1983 (important): kernel", "ALAS-2025-1977 (important): kernel"),
    ("Wordle today: Answer, hints for July 2, 2026", "Wordle today: Answer, hints for July 1, 2026"),
    ("Upgrading the agent platform to v2", "Upgrading the agent platform to v3"),
])
def test_different_numbers_are_different_stories(a: str, b: str):
    assert not is_same_story(a, b)


def test_publisher_ending_with_digits_still_matches():
    """9to5Mac and 9to5Google only. An ending such as "- News24" keeps the titles apart."""
    title = "iOS 27 adds an all-new app to your iPhone’s Home Screen"
    assert is_same_story(title, f"{title.replace('’', chr(39))} - 9to5Mac")


@pytest.mark.parametrize("a,b", [
    ("US GDP up 3.2%", "US GDP up 2.3%"),
    ("OpenSSL 3.2.1 released", "OpenSSL 3.1.2 released"),
    ("Cut to 2½%", "Cut to 3½%"),
    ("Startup raises $10bn in new funding round", "Startup raises $15bn in new funding round"),
    ("Lions beat Bears 2 to 1 in the final", "Lions beat Bears 1 to 2 in the final"),
    ("新製品の発表会 12月14日", "新製品の発表会 12月15日"),
    ("Cut to 2½%", "Cut to 2¼%"),
    ("GDP +3.2%", "GDP -3.2%"),
    ("GDP grows .5%", "GDP grows 5%"),
    ("Tonight’s low: -12°C", "Tonight’s low: 12°C"),
    ("Train journey cut to 2hr30min", "Train journey cut to 1hr45min"),
    ("New financing for firms with <50 employees", "New financing for firms with >50 employees"),
    ("Weekend reception shifts - 9to5am", "Weekend reception shifts - 9to5pm"),
    ("Best monitors with a 5' cable", 'Best monitors with a 5" cable'),
    ("New ports run at 5Gb/s", "New ports run at 5GB/s"),
])
def test_words_with_digits_must_match_as_written(a: str, b: str):
    assert title_similarity(a, b) >= 80  # near-identical apart from the number
    assert not is_same_story(a, b)


@pytest.mark.parametrize("a,b", [
    ("Apple launches iOS 27", "Apple launches iOS 27 - 9to5Mac"),
    ("Pixel 12 is here", "Pixel 12 is here | 9to5Google.com"),
])
def test_9to5_site_name_is_ignored_on_short_titles(a: str, b: str):
    assert is_same_story(a, b)


@pytest.mark.parametrize("a,b", [("  ", "\t"), (" ", " "), ("- 9to5Mac", " - 9to5Mac")])
def test_titles_with_nothing_to_compare_never_match(a: str, b: str):
    assert title_similarity("  ", "\t") == 0.0
    assert not is_same_story(a, b, threshold=0)


def test_capitals_in_other_words_do_not_split_a_story():
    assert is_same_story("Court Forces Kalshi to Stop 24 Contracts", "Court forces Kalshi to stop 24 contracts")
