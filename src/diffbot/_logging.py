"""Redact the Diffbot API token from ``httpx`` request logs.

Several Diffbot endpoints take the token as a ``token=`` query parameter, and
``httpx`` logs full request URLs at ``INFO``.
"""

import logging
import re
from typing import Any, Optional

import httpx

# A URL on diffbot.com or any subdomain; other hosts' URLs are left alone.
_DIFFBOT_URL_RE = re.compile(r"https?://(?:[\w-]+\.)*diffbot\.com(?::\d+)?[/?][^\s\"]*", re.IGNORECASE)
_TOKEN_RE = re.compile(r"([?&]token=)[^&#\s\"']+")


def _redact(text: str) -> str:
    return _DIFFBOT_URL_RE.sub(lambda url: _TOKEN_RE.sub(r"\1REDACTED", url.group()), text)


def _redact_arg(arg: Any) -> Any:
    """Redact a string or ``httpx.URL`` log argument; anything else is returned as is."""
    if isinstance(arg, str):
        return _redact(arg)
    if isinstance(arg, httpx.URL):
        url = str(arg)
        redacted = _redact(url)
        return arg if redacted == url else httpx.URL(redacted)
    return arg


def _message(record: logging.LogRecord) -> Optional[str]:
    try:
        return record.getMessage()
    except Exception:  # never break logging
        return None


class _TokenRedactingFilter(logging.Filter):
    """Rewrite ``token=<value>`` in diffbot.com URLs to ``token=REDACTED``. Never drops a record."""

    def filter(self, record: logging.LogRecord) -> bool:
        original = _message(record)
        if original is not None and _redact(original) == original:
            return True

        if isinstance(record.msg, str):
            record.msg = _redact(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(_redact_arg(arg) for arg in record.args)
        elif isinstance(record.args, dict):
            record.args = {key: _redact_arg(value) for key, value in record.args.items()}

        # Redacting piece by piece isn't always enough: the token may be a separate
        # argument to a "token=%s" template, or sit inside some other object. Then
        # replace the whole record with the redacted formatted message.
        if original is not None and _message(record) != _redact(original):
            record.msg = _redact(original)
            record.args = ()
        return True


_FILTER = _TokenRedactingFilter()


def install_httpx_token_filter() -> None:
    """Attach the redacting filter to the ``httpx`` logger. Safe to call repeatedly:
    ``addFilter`` ignores a filter that is already attached. Logger levels are not changed."""
    logging.getLogger("httpx").addFilter(_FILTER)
