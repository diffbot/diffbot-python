"""Exception hierarchy for the Diffbot SDK."""

import json
import re
from typing import Any, Dict, List, Optional, Union

# ``token=<value>``, including the percent-encoded and JSON-escaped forms of ``=``.
_TOKEN_PARAM_RE = re.compile(r"""(token(?:=|%3D|\\u003d))[^&#\s"'<>\\]+""", re.IGNORECASE)

#: Longest ``str()`` of any SDK error, in characters. ``APIError.body`` is never cut.
MAX_ERROR_LENGTH = 1000
_MAX_DETAIL_LENGTH = 900  # leaves room for the "Diffbot API error 500: " prefix
_MAX_BODY_EXCERPT = 200
_CUT_MARKER = "... [truncated]"


def _cap(text: str, limit: int = MAX_ERROR_LENGTH) -> str:
    """Cut ``text`` to ``limit`` characters, ending with a marker if anything was cut."""
    return text if len(text) <= limit else text[: limit - len(_CUT_MARKER)] + _CUT_MARKER


def _char_pattern(char: str) -> str:
    """Every spelling of ``char`` a token can be echoed in: literal, percent-encoded (once
    or more), and the escapes used by JSON and by ``repr`` of bytes."""
    utf8 = char.encode("utf-8", "surrogatepass")
    units = char.encode("utf-16-be", "surrogatepass").hex()
    spellings = [
        rf"\\?{re.escape(char)}",
        "(?i:" + "".join(f"%(?:25)*{byte:02x}" for byte in utf8) + ")",
        "(?i:" + "".join(rf"\\u{units[i : i + 4]}" for i in range(0, len(units), 4)) + ")",
        "".join(rf"\\x{byte:02x}" for byte in utf8),
    ]
    if char == " ":
        spellings.append(r"\+")
    return f"(?:{'|'.join(spellings)})"


def redact_literal(text: str, token: str) -> str:
    """Replace every occurrence of ``token``, raw or encoded, with ``REDACTED``."""
    return re.sub("".join(map(_char_pattern, token)), "REDACTED", text) if token else text


def _scrub(text: str, token: Optional[str]) -> str:
    """Remove ``token=`` values and any occurrence of ``token`` from ``text``."""
    return _TOKEN_PARAM_RE.sub(r"\1REDACTED", redact_literal(text, token or ""))


def _scrub_arg(value: Any, token: Optional[str]) -> Any:
    if isinstance(value, str):
        return _scrub(value, token)
    if isinstance(value, (bytes, bytearray)):
        text = value.decode("utf-8", "surrogateescape")
        return type(value)(_scrub(text, token).encode("utf-8", "surrogateescape"))
    if isinstance(value, (tuple, list)):
        return type(value)([_scrub_arg(item, token) for item in value])
    return value


def scrub_exception(exc: BaseException, token: Optional[str]) -> None:
    """Remove ``token`` from an HTTP library's exception and everything chained to it.

    The exceptions are edited in place, so callers still see the original types. A
    chained exception that can't be cleaned this way is unlinked instead.
    """
    pending, seen = [exc], set()
    while pending:
        current = pending.pop()
        seen.add(id(current))
        current.args = _scrub_arg(current.args, token)
        for link in ("__cause__", "__context__"):
            chained = getattr(current, link)
            if chained is None or id(chained) in seen:
                continue
            chained.args = _scrub_arg(chained.args, token)
            shown = f"{chained}\n{chained!r}"
            if _scrub(shown, token) != shown:
                suppress = current.__suppress_context__
                setattr(current, link, None)
                current.__suppress_context__ = suppress
            else:
                pending.append(chained)


def _detail_text(detail: Any) -> Optional[str]:
    """The text of a ``detail`` member: a string, or a list of validation errors like
    ``{"loc": ["body", "messages"], "msg": "Field required"}``. ``None`` for other shapes."""
    if isinstance(detail, str):
        return detail
    if not isinstance(detail, list):
        return None
    problems: List[str] = []
    for item in detail:
        if isinstance(item, str):
            problems.append(item)
        elif isinstance(item, dict) and isinstance(item.get("msg"), str):
            loc = item.get("loc")
            parts = loc if isinstance(loc, list) else []
            where = ".".join(str(part) for part in parts if isinstance(part, (str, int)))
            problems.append(f"{where}: {item['msg']}" if where else item["msg"])
    return "; ".join(problems) or None


class DiffbotError(Exception):
    """Base class for all Diffbot SDK errors. ``str()`` is at most
    :data:`MAX_ERROR_LENGTH` characters and ends in ``... [truncated]`` if it was cut."""

    def __init__(self, *args: Any):
        super().__init__(*(_cap(arg) if isinstance(arg, str) else arg for arg in args))


class ValidationError(DiffbotError):
    """Client-side validation failed (e.g. missing token, malformed argument)."""


class APIError(DiffbotError):
    """The Diffbot API returned an error response.

    ``body``, ``message``, ``request_id``, ``headers`` and ``str()`` have ``token=``
    values replaced with ``REDACTED``, as well as any occurrence of ``token`` (the
    client's API token, which the SDK passes in). ``body`` holds the full text;
    ``message`` and ``str()`` are shortened if the server's message is very long.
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
        except (ValueError, RecursionError):
            data = None
        if isinstance(data, dict):
            # Several Diffbot APIs use ``{"errorCode": ..., "error": "..."}`` instead of
            # ``message``; fall back to it (parity with the TypeScript SDK).
            message = data.get("message")
            if not isinstance(message, str):
                message = data.get("error")
            if isinstance(message, dict):
                message = message.get("message")
            # The LLM APIs use ``{"detail": ...}``.
            if not isinstance(message, str):
                message = _detail_text(data.get("detail"))
            # Scrubbed again because JSON decoding can reveal an escaped token.
            if isinstance(message, str):
                self.message = _cap(_scrub(message, token), _MAX_DETAIL_LENGTH)
            request_id = data.get("requestId")
            self.request_id = _scrub(request_id, token) if isinstance(request_id, str) else None
        # Cut only after scrubbing, so no partial token survives.
        self._detail = self.message or _cap(self.body, _MAX_BODY_EXCERPT)
        super().__init__(f"Diffbot API error {status_code}: {self._detail}")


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
        self.retry_after = None if retry_after is None else _scrub(retry_after, token)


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


class InvalidResponseError(APIError, ValueError):
    """The API answered with success, but the body can't be used: it is not valid JSON, has
    the wrong type, or lacks what the call promises.

    Also a ``ValueError``, because a bare ``json.JSONDecodeError`` used to be raised here.
    """

    def __init__(
        self,
        status_code: int,
        body: str,
        reason: str,
        headers: Optional[Dict[str, str]] = None,
        *,
        token: Optional[str] = None,
    ):
        super().__init__(status_code, body, headers=headers, token=token)
        excerpt = f": {_cap(self.body, _MAX_BODY_EXCERPT)}" if self.body else ""
        self.message = self._detail = f"{reason}{excerpt}"
        self.args = (_cap(f"Diffbot API error {status_code}: {self._detail}"),)


class ExtractionError(DiffbotError):
    """The Diffbot API returned a 200 but reported an extraction failure.

    ``error`` is the server's full text with the API token removed; ``str()`` is capped.
    """

    def __init__(self, error_code: Union[int, str], error: str, *, token: Optional[str] = None):
        self.error_code = _scrub(error_code, token) if isinstance(error_code, str) else error_code
        self.error = _scrub(error, token)
        super().__init__(f"Diffbot extraction error {self.error_code}: {self.error}")
