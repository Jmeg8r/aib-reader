"""Time helpers: strict ``since`` parsing and UTC normalization.

WHY: time-window queries are only correct if every timestamp is timezone-aware
UTC and ``since`` has one unambiguous grammar. Invalid input raises (no silent
default) per the design contract.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from dateutil import parser as _dateparser

_SINCE_RE = re.compile(r"^\s*(\d+)\s*([hdw])\s*$", re.IGNORECASE)
_UNIT_TO_HOURS = {"h": 1, "d": 24, "w": 24 * 7}
# The only timestamps ``since_fetched`` accepts. Every part has a fixed number of digits, so
# a cut-off or run-together value cannot match as something else.
_TIMESTAMP_RE = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"([T ]([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9](\.[0-9]+)?)?"
    r"(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])?)?"
)


def to_utc(dt: datetime) -> datetime:
    """Return ``dt`` as timezone-aware UTC. Naive datetimes are assumed UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_since(since: str, *, now: datetime | None = None) -> datetime:
    """Resolve a ``since`` argument to a UTC cutoff datetime (the lower bound).

    Accepts a suffix duration (``"24h"``, ``"7d"``, ``"2w"``) interpreted as
    "now minus that span", or an absolute ISO-8601 timestamp. Raises
    ``ValueError`` on anything else — there is no silent default. Digits finer than a
    microsecond, the precision of every stored time, are dropped.
    """
    if since is None or not str(since).strip():
        raise ValueError("`since` is required (e.g. '24h', '7d', or an ISO-8601 timestamp)")

    now = to_utc(now) if now is not None else now_utc()

    # WHY the whole conversion is inside: a well-formed value can still be out of range, in
    # the number, the subtraction or the move to UTC.
    try:
        cutoff = _duration_cutoff(str(since), now)
        # Fall back to absolute ISO-8601.
        return cutoff if cutoff is not None else to_utc(_dateparser.isoparse(str(since)))
    except (ValueError, OverflowError) as exc:
        raise ValueError(
            f"invalid `since`={since!r}: expected duration like '24h'/'7d'/'2w' "
            f"or an ISO-8601 timestamp, within the range of dates Python supports"
        ) from exc


def parse_since_fetched(since_fetched: str, *, now: datetime) -> datetime:
    """Resolve a ``since_fetched`` argument to a UTC cutoff datetime (the lower bound).

    Accepts the durations ``since`` does, a date (``"2026-06-01"``), or a date and time
    (``"2026-06-01T12:00"``, or with a space; seconds, a fraction and ``Z`` or an offset
    like ``+02:00`` are optional). No offset means UTC. Raises ``ValueError`` on anything
    else. Digits finer than a microsecond are dropped.

    WHY not the parser ``since`` uses: it reads some timestamps as another time,
    such as ``"20260601120000"`` as 20:00. ``since`` keeps it so existing calls behave as
    they did.
    """
    try:
        if not isinstance(since_fetched, str):
            raise ValueError("not text")
        cutoff = _duration_cutoff(since_fetched, to_utc(now))
        if cutoff is not None:
            return cutoff
        if not _TIMESTAMP_RE.fullmatch(since_fetched):
            raise ValueError("not an accepted form")
        return to_utc(datetime.fromisoformat(since_fetched))
    except (ValueError, OverflowError) as exc:
        raise ValueError(
            f"invalid `since_fetched`={since_fetched!r}: expected duration like "
            f"'24h'/'7d'/'2w', a date like '2026-06-01', or a date and time like "
            f"'2026-06-01T12:00:00Z', within the range of dates Python supports"
        ) from exc


def _duration_cutoff(text: str, now: datetime) -> datetime | None:
    """``now`` minus the duration ``text`` names, or None when it is not a duration."""
    m = _SINCE_RE.match(text)
    if m is None:
        return None
    return now - timedelta(hours=int(m.group(1)) * _UNIT_TO_HOURS[m.group(2).lower()])
