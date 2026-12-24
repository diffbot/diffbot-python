"""Injection-safe helpers for building DQL queries. Pure functions, no I/O.

Every free-text value goes through :func:`quote`, so it can't break out of its string
literal. In the builders, ``None`` and blank strings mean "no filter".

    >>> from diffbot import dql
    >>> dql.build_organization_query(name="Diffbot", min_employees=10)
    'type:Organization name:"Diffbot" nbEmployees>=10'

Old articles are only returned when the archive is searched::

    query = dql.build_news_query(mentions="Diffbot", since=since)
    db.dql(query, search_archive=dql.needs_archive(since))
"""

import math
import re
import sys
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import List, Optional, Sequence, Union

from .errors import ValidationError

__all__ = [
    "DQLBuildError",
    "MAX_VALUE_LENGTH",
    "ARCHIVE_THRESHOLD_DAYS",
    "quote",
    "validate_date",
    "validate_language",
    "needs_archive",
    "build_organization_query",
    "build_person_query",
    "build_news_query",
]

#: Longest free-text value :func:`quote` accepts (after trimming).
MAX_VALUE_LENGTH = 200
#: Default age, in days, past which :func:`needs_archive` returns ``True``.
ARCHIVE_THRESHOLD_DAYS = 150

# C0 and C1 controls, DEL, and the Unicode line/paragraph separators.
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
_LANGUAGE_RE = re.compile(r"[a-z]{2}")
# YYYY-MM-DD, optionally followed by an ISO-8601 time and offset (which are dropped).
_DATE_RE = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2})"
    r"(?:[Tt ][0-9]{2}:[0-9]{2}(?::[0-9]{2}(?:\.[0-9]+)?)?(?:[Zz]|[+-][0-9]{2}:?[0-9]{2})?)?"
)

DateValue = Union[str, date]


class DQLBuildError(ValidationError, ValueError):
    """A value can't be safely or meaningfully put into a DQL query.

    Both a :class:`~diffbot.ValidationError` and a ``ValueError``.
    """


def _check_text(value: str, field: str) -> str:
    """Reject non-strings and control characters, then trim. Checked before trimming so
    a leading or trailing newline is rejected like any other."""
    if not isinstance(value, str):
        raise DQLBuildError(f"{field} must be a string")
    if _CONTROL_RE.search(value):
        raise DQLBuildError(f"{field} must not contain newlines or control characters")
    return value.strip()


def quote(value: str, *, field: str = "value") -> str:
    """Return ``value`` as a double-quoted DQL string literal.

    Surrounding whitespace is trimmed and backslashes and double quotes are escaped.
    Raises :class:`DQLBuildError` for a non-string, an empty value, any control
    character, or more than :data:`MAX_VALUE_LENGTH` characters. ``field`` names the
    value in the error message.
    """
    text = _check_text(value, field)
    if not text:
        raise DQLBuildError(f"{field} must not be empty")
    if len(text) > MAX_VALUE_LENGTH:
        raise DQLBuildError(f"{field} must be at most {MAX_VALUE_LENGTH} characters")
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def validate_date(value: DateValue, *, field: str = "date") -> str:
    """Return ``value`` as ``YYYY-MM-DD``.

    Accepts a ``date``/``datetime``, a ``YYYY-MM-DD`` string, or an ISO-8601 datetime
    string (its date part is used as written, without timezone conversion).
    """
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    match = _DATE_RE.fullmatch(_check_text(value, field))
    if match:
        try:
            return date.fromisoformat(match.group(1)).isoformat()
        except ValueError:  # e.g. month 13
            pass
    raise DQLBuildError(f"{field} must be an ISO-8601 date (YYYY-MM-DD)")


def validate_language(value: str, *, field: str = "language") -> str:
    """Return ``value`` if it is a two-letter lowercase (ISO 639-1 style) language code.

    Only the shape is checked, not whether the code is assigned.
    """
    code = _check_text(value, field)
    if not _LANGUAGE_RE.fullmatch(code):
        raise DQLBuildError(f"{field} must be a two-letter lowercase code, e.g. 'en'")
    return code


def _today() -> date:
    return datetime.now(timezone.utc).date()


def needs_archive(date_str: DateValue, *, threshold_days: int = ARCHIVE_THRESHOLD_DAYS) -> bool:
    """``True`` if ``date_str`` is more than ``threshold_days`` days before today (UTC).

    Use it to decide ``dql(..., search_archive=...)``. Raises :class:`DQLBuildError`
    for a value :func:`validate_date` rejects.
    """
    then = date.fromisoformat(validate_date(date_str))
    return (_today() - then).days > threshold_days


# ---- Builders ---------------------------------------------------------------


def _optional(value: Optional[str], field: str) -> Optional[str]:
    """``None`` for an unset (``None`` or blank) filter, else the trimmed value."""
    if value is None:
        return None
    return _check_text(value, field) or None


def _text_clause(clauses: List[str], dql_field: str, value: Optional[str], field: str) -> None:
    text = _optional(value, field)
    if text is not None:
        clauses.append(f"{dql_field}:{quote(text, field=field)}")


def _number(value: float, field: str, *, integer: bool) -> str:
    kinds = (int,) if integer else (int, float)
    if isinstance(value, bool) or not isinstance(value, kinds) or not 0 <= value < math.inf:
        kind = "integer" if integer else "number"
        raise DQLBuildError(f"{field} must be a non-negative {kind}")
    if value > sys.float_info.max:
        raise DQLBuildError(f"{field} is too large")
    # Not ``str(value)``, which can use an exponent. DQL only takes plain decimals.
    return str(int(value)) if value == int(value) else format(Decimal(repr(float(value))), "f")


def _range_clauses(
    clauses: List[str],
    dql_field: str,
    low: Optional[float],
    high: Optional[float],
    low_name: str,
    high_name: str,
    *,
    integer: bool,
) -> None:
    if low is not None:
        clauses.append(f"{dql_field}>={_number(low, low_name, integer=integer)}")
    if high is not None:
        clauses.append(f"{dql_field}<={_number(high, high_name, integer=integer)}")
    if low is not None and high is not None and low > high:
        raise DQLBuildError(f"{low_name} must not be greater than {high_name}")


def _require_filter(clauses: List[str]) -> None:
    if not clauses:
        raise DQLBuildError("provide at least one search filter")


def _homepage(value: str) -> str:
    """``https://www.Example.com/`` -> ``example.com`` (any path is kept)."""
    value = re.sub(r"^https?://", "", value, flags=re.IGNORECASE)
    value = re.sub(r"^www\.", "", value, flags=re.IGNORECASE).rstrip("/")
    host, slash, path = value.partition("/")
    return host.lower() + slash + path


def build_organization_query(
    *,
    name: Optional[str] = None,
    homepage: Optional[str] = None,
    industry: Optional[str] = None,
    city: Optional[str] = None,
    country: Optional[str] = None,
    min_employees: Optional[int] = None,
    max_employees: Optional[int] = None,
    min_revenue: Optional[float] = None,
    max_revenue: Optional[float] = None,
    is_public: Optional[bool] = None,
) -> str:
    """A ``type:Organization`` query. At least one filter is required.

    ``homepage`` has its scheme, ``www.`` and trailing ``/`` removed. ``industry``
    matches ``categories.name``. Revenue bounds apply to ``revenue.value``.
    """
    clauses: List[str] = []
    _text_clause(clauses, "name", name, "name")
    home = _optional(homepage, "homepage")
    if home is not None:
        clauses.append(f"homepageUri:{quote(_homepage(home), field='homepage')}")
    _text_clause(clauses, "categories.name", industry, "industry")
    _text_clause(clauses, "location.city.name", city, "city")
    _text_clause(clauses, "location.country.name", country, "country")
    _range_clauses(
        clauses, "nbEmployees", min_employees, max_employees, "min_employees", "max_employees", integer=True
    )
    _range_clauses(
        clauses, "revenue.value", min_revenue, max_revenue, "min_revenue", "max_revenue", integer=False
    )
    if is_public is not None:
        if not isinstance(is_public, bool):
            raise DQLBuildError("is_public must be a bool")
        clauses.append(f"isPublic:{'true' if is_public else 'false'}")
    _require_filter(clauses)
    return " ".join(["type:Organization", *clauses])


def build_person_query(
    *,
    name: Optional[str] = None,
    employer: Optional[str] = None,
    title: Optional[str] = None,
    city: Optional[str] = None,
    country: Optional[str] = None,
    current_only: bool = False,
) -> str:
    """A ``type:Person`` query. At least one filter is required.

    When both ``employer`` and ``title`` are given they must match the same employment.
    ``current_only=True`` restricts ``employer``/``title`` to current employments.
    """
    clauses: List[str] = []
    _text_clause(clauses, "name", name, "name")
    job: List[str] = []
    _text_clause(job, "employer.name", employer, "employer")
    _text_clause(job, "title", title, "title")
    if job and current_only:
        job.append("isCurrent:true")
    if len(job) > 1:
        clauses.append("employments.{" + " ".join(job) + "}")
    elif job:
        clauses.append(f"employments.{job[0]}")
    _text_clause(clauses, "location.city.name", city, "city")
    _text_clause(clauses, "location.country.name", country, "country")
    _require_filter(clauses)
    return " ".join(["type:Person", *clauses])


def build_news_query(
    *,
    mentions: Union[str, Sequence[str], None] = None,
    text: Optional[str] = None,
    title: Optional[str] = None,
    publisher: Optional[str] = None,
    language: Optional[str] = None,
    since: Optional[DateValue] = None,
    until: Optional[DateValue] = None,
) -> str:
    """A ``type:Article`` query, newest first (``sortBy:date``).

    ``mentions`` matches ``tags.label``; a sequence matches any of its terms. At least
    one of ``mentions``, ``text``, ``title``, ``publisher``, ``since`` or ``until`` is
    required (``language`` alone is too broad). ``since``/``until`` are inclusive.
    """
    clauses: List[str] = []
    if mentions is None or isinstance(mentions, str):
        _text_clause(clauses, "tags.label", mentions, "mentions")
    else:
        terms = [t for t in (_optional(m, "mentions") for m in mentions) if t is not None]
        quoted = [quote(t, field="mentions") for t in terms]
        if len(quoted) == 1:
            clauses.append(f"tags.label:{quoted[0]}")
        elif quoted:
            clauses.append(f"tags.label:or({','.join(quoted)})")
    _text_clause(clauses, "text", text, "text")
    _text_clause(clauses, "title", title, "title")
    _text_clause(clauses, "siteName", publisher, "publisher")

    bounds = []
    for value, field in ((since, "since"), (until, "until")):
        if isinstance(value, str):
            value = _optional(value, field)
        bounds.append(None if value is None else validate_date(value, field=field))
    since_day, until_day = bounds
    if since_day and until_day and since_day > until_day:
        raise DQLBuildError("since must not be after until")
    if not (clauses or since_day or until_day):
        _require_filter(clauses)

    lang = _optional(language, "language")
    if lang is not None:
        clauses.append(f'language:"{validate_language(lang)}"')
    if since_day:
        clauses.append(f'date>="{since_day}"')
    if until_day:
        clauses.append(f'date<="{until_day}"')
    return " ".join(["type:Article", *clauses, "sortBy:date"])
