"""Exception hierarchy for the Diffbot SDK."""

import json
import re
from typing import Dict, Optional
from urllib.parse import quote

# ``token=<value>``, including the percent-encoded and JSON-escaped forms of ``=``.
_TOKEN_PARAM_RE = re.compile(r"""(token(?:=|%3D|\\u003d))[^&#\s"'<>\\]+""", re.IGNORECASE)


def _scrub(text: str, token: Optional[str]) -> str:
    """Remove ``token=`` values and any literal occurrence of ``token`` from ``text``."""
    if token:
        for secret in (token, quote(token, safe="")):
            text = text.replace(secret, "REDACTED")
    return _TOKEN_PARAM_RE.sub(r"\1REDACTED", text)


class DiffbotError(Exception):
    """Base class for all Diffbot SDK errors."""


class ValidationError(DiffbotError):
    """Client-side validation failed (e.g. missing token, malformed argument)."""


class APIError(DiffbotError):
    """The Diffbot API returned an error response.

    ``body``, ``message``, ``request_id``, ``headers`` and ``str()`` have ``token=``
    values replaced with ``REDACTED``, as well as any occurrence of ``token`` (the
    client's API token, which the SDK passes in).
    """

    def __init__(
        self,
        status_code: int,
        body: str,
        headers: Optional[Dict[str, str]] = None,
        *,
        token: Optional[str] = None,
    ):
        self.status_code = status_code
        self.body = _scrub(body, token)
        self.headers = None if headers is None else {k: _scrub(v, token) for k, v in headers.items()}
        self.message: Optional[str] = None
        self.request_id: Optional[str] = None
        try:
            data = json.loads(body)
        except ValueError:
            data = None
        if isinstance(data, dict):
            # Several Diffbot APIs use ``{"errorCode": ..., "error": "..."}`` instead of
            # ``message``; fall back to it (parity with the TypeScript SDK).
            message = data.get("message")
            if not isinstance(message, str):
                message = data.get("error")
            # Scrubbed again because JSON decoding can reveal an escaped token.
            self.message = _scrub(message, token) if isinstance(message, str) else None
            request_id = data.get("requestId")
            self.request_id = _scrub(request_id, token) if isinstance(request_id, str) else None
        # Truncate only after scrubbing, so no partial token survives.
        display = self.message or (self.body[:200] + ("..." if len(self.body) > 200 else ""))
        super().__init__(f"Diffbot API error {status_code}: {display}")


class AuthError(APIError):
    """Authentication failed (401, 403)."""


class RateLimitError(APIError):
    """Rate limit exceeded (429)."""

    def __init__(
        self,
        status_code: int,
        body: str,
        retry_after: Optional[str] = None,
        headers: Optional[Dict[str, str]] = None,
        *,
        token: Optional[str] = None,
    ):
        super().__init__(status_code, body, headers=headers, token=token)
        self.retry_after = retry_after


class NotFoundError(APIError):
    """A 404 from an endpoint with a documented "not found" shape (e.g. a missing job or report)."""


class JobError(APIError):
    """A job (crawl or bulk) that completed its HTTP request successfully but reports a
    failed status internally.

    Subclasses :class:`APIError` so existing ``except APIError`` sites keep working;
    ``isinstance(err, JobError)`` distinguishes it from a transport-level failure.
    """

    def __init__(self, job_name: str, message: str, *, token: Optional[str] = None):
        super().__init__(500, message, token=token)
        self.job_name = job_name


class ExtractionError(DiffbotError):
    """The Diffbot API returned a 200 but reported an extraction failure."""

    def __init__(self, error_code: int, error: str):
        self.error_code = error_code
        self.error = error
        super().__init__(f"Diffbot extraction error {error_code}: {error}")
