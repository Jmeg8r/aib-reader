"""Deduplication helpers.

Strategy (per the design doc):
  1. canonical-URL exact match (normalize scheme/host, strip tracking params)
  2. content_hash fallback (title + summary)
  3. title match against a pool of survivors: ``is_same_story`` across feeds, or
     the same title close in time within one feed. ``api._store_with_dedup`` builds the pool
Duplicates point at a survivor via ``canonical_item_id``.

This module implements the deterministic pure pieces now (``canonical_url``,
``content_hash``, and the title rules). Survivor selection over the store is in
``api.py``.
"""

from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from rapidfuzz import fuzz

# WHAT: query params that are tracking noise, not content identity.
# WHY: the same article shared across feeds differs only by these — strip them
# so canonical URLs match.
_TRACKING_PREFIXES = ("utm_", "mc_", "mkt_", "pk_", "hsa_", "_hs")
_TRACKING_EXACT = {
    "ref",
    "ref_src",
    "ref_url",
    "source",
    "fbclid",
    "gclid",
    "igshid",
    "cmpid",
    "spm",
    "scid",
    "yclid",
    "wt_mc",
    "ncid",
}

# Default fuzzy-title threshold for "same story" (0-100). Repeats from another site
# can differ by a publisher name or a first name and score in the high 80s.
FUZZY_TITLE_THRESHOLD = 85

# WHY: some feeds add the site name to a title. These two have digits in theirs, which must
# not count as a number the other title lacks.
_NINE_TO_FIVE_ENDING = re.compile(r"(?:^|\s)[-|\u2013\u2014]\s9to5(?:mac|google)(?:\.com)?$", re.IGNORECASE)


def _is_tracking_param(key: str) -> bool:
    k = key.lower()
    return k in _TRACKING_EXACT or k.startswith(_TRACKING_PREFIXES)


def canonical_url(url: str) -> str:
    """Normalize a URL for dedup: lowercase scheme/host, drop default ports and
    fragments, strip tracking params, and remove a trailing slash on the path.

    Best-effort and total: returns the input stripped if it cannot be parsed,
    never raises.
    """
    if not url:
        return ""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url.strip()

    host = (parts.hostname or "").lower()
    if not host:
        # No host -> not a canonicalizable URL (relative path or garbage).
        # Return it stripped rather than fabricating an "http:" scheme.
        return url.strip()

    scheme = (parts.scheme or "http").lower()
    if host.startswith("www."):
        host = host[4:]

    # WHY the guard: urlsplit accepts "host:port" with a non-numeric or
    # out-of-range port and only raises ValueError when .port is read. This
    # function is documented as total, and feed ids are derived from it while
    # loading feeds.yaml, so a raise here aborted every poll.
    try:
        port = parts.port
    except ValueError:
        return url.strip()

    # Drop default ports.
    netloc = host
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{host}:{port}"

    path = parts.path or "/"
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")

    kept = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False) if not _is_tracking_param(k)]
    kept.sort()
    query = urlencode(kept)

    return urlunsplit((scheme, netloc, path, query, ""))  # fragment dropped


def content_hash(title: str | None, summary: str | None) -> str:
    """Stable fallback identity for items lacking a usable URL/guid."""
    basis = f"{(title or '').strip().lower()}\n{(summary or '').strip().lower()}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()


def normalize_title(title: str | None) -> str:
    """Lower case, straight apostrophes and single spaces, for comparison only."""
    straight = (title or "").replace("\u2019", "'").replace("\u2018", "'")
    return " ".join(straight.lower().split())


def title_similarity(a: str | None, b: str | None) -> float:
    """0-100 similarity between two whole titles, in any word order. Words that only one
    title has lower the score. A missing or blank title scores 0."""
    left, right = normalize_title(a), normalize_title(b)
    if not left or not right:
        return 0.0
    return float(fuzz.token_sort_ratio(left, right))


def _number_words(title: str) -> list[str]:
    """The number words of a title, in order: words (split on whitespace) containing a character
    that ``str.isnumeric`` accepts, such as "5", "½" or "Ⅳ". Pass the title as the feed
    wrote it, because marks and capitals can change the meaning: "<50" and ">50", "5Gb/s"
    and "5GB/s"."""
    return [w for w in title.split() if any(c.isnumeric() for c in w)]


def is_same_title(a: str | None, b: str | None) -> bool:
    """True when two titles are equal after ``normalize_title``, and their number
    words (see ``_number_words``) are equal as written. Blank titles never match."""
    if _number_words(a or "") != _number_words(b or ""):
        return False
    return normalize_title(a) != "" and normalize_title(a) == normalize_title(b)


def is_same_story(a: str | None, b: str | None, threshold: int = FUZZY_TITLE_THRESHOLD) -> bool:
    """True when two titles from different feeds are near-identical and their number
    words (see ``_number_words``) are the same, in the same order, after a 9to5Mac or 9to5Google
    ending is removed. It checks titles only: the caller chooses which items to compare.

    WHY not parse the numbers: signs, units, dates and versions have too many forms, and a
    misread one hides a story. A number written another way only leaves a repeat visible.
    """
    left, right = (_NINE_TO_FIVE_ENDING.sub("", (t or "").strip()) for t in (a, b))
    if not left or not right or _number_words(left) != _number_words(right):
        return False
    return title_similarity(left, right) >= threshold


def feed_id(url: str) -> str:
    """Stable 16-hex id for a feed URL (sha256 of its canonical_url).

    WHY: Feed identity must be deterministic and URL-based so the same id is
    produced whether the feed is first seen via OPML import or a later add_feed
    call. Consistent with the content_hash pattern above.
    """
    return hashlib.sha256(canonical_url(url).encode()).hexdigest()[:16]


def item_surrogate_id(
    canonical_url_value: str | None,
    guid: str | None = None,
    content_hash_value: str | None = None,
) -> str:
    """Stable 16-hex surrogate id for an item: the dedup *survivor* key.

    Hashes the first available identity in priority order:
    ``canonical_url`` → ``guid`` → ``content_hash``. WHY this is the dedup
    keystone: two items sharing a canonical_url hash to the SAME id, so a
    PRIMARY KEY on items(id) + INSERT OR IGNORE collapses exact duplicates with
    no extra query. Fuzzy ("same story", different URL) duplicates get their own
    id and instead point ``canonical_item_id`` at the survivor.

    The fetcher replaces this id for some entries: see ``shared_link_item_id``.

    Raises ValueError if no identity is available — an item with no url, guid, or
    content is not addressable and must not be silently dropped.
    """
    basis = (canonical_url_value or "").strip() or (guid or "").strip() or (content_hash_value or "").strip()
    if not basis:
        raise ValueError("item_surrogate_id: need at least one of canonical_url, guid, content_hash")
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]


def shared_link_item_id(canonical_url_value: str, guid: str) -> str:
    """Stable 16-hex id made from the link and the guid together, for entries the link alone
    cannot tell apart. ``fetcher._separate_shared_links`` decides which entries get it."""
    return hashlib.sha256(f"{canonical_url_value}\u0000{guid}".encode()).hexdigest()[:16]
