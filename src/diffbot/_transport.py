"""Shared request-shaping and response-handling helpers for the sync and async clients.

Both ``Diffbot`` and ``DiffbotAsync`` delegate here so the two don't carry duplicate
copies of retry/timeout/error-raising logic; the only difference between them is
whether the underlying ``httpx.Client``/``httpx.AsyncClient`` call is awaited.
"""

import asyncio
import random
import re
import time
from dataclasses import dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Any, Dict, Optional, Sequence, Union

import httpx

from ._logging import redacting
from ._numbers import check_integer, check_seconds, check_timeout
from .errors import (
    APIError,
    AuthError,
    InvalidResponseError,
    NotFoundError,
    RateLimitError,
    ValidationError,
    scrub_exception,
)

QueryParamValue = Union[str, int, float, bool]
QueryParams = Dict[str, Union[QueryParamValue, Sequence[QueryParamValue], None]]


@dataclass
class RetryPolicy:
    """Retry policy for transient failures (429, 5xx, connection errors).

    ``max_attempts`` counts the initial try, so ``3`` means up to 2 retries. Disable
    per client with ``retry=False`` on the client constructor; disable per call with
    ``retryable=False`` — required for requests that change state. The SDK sends crawl
    create and delete (``GET`` requests that change state) once, whatever the policy.

    ``max_delay`` (seconds) caps the exponential backoff and is also the ceiling for
    a server's ``Retry-After``: if a 429/5xx asks for a longer wait (seconds or
    HTTP-date form), the SDK does not sleep or retry and raises at once —
    ``RateLimitError`` with ``retry_after`` set, or ``APIError`` (header in
    ``headers``) for a 5xx.

    ``max_attempts`` must be at least 1 and the delays finite and not negative;
    anything else raises ``ValidationError``.
    """

    max_attempts: int = 3
    base_delay: float = 0.25
    max_delay: float = 5.0
    jitter: bool = True

    def __post_init__(self) -> None:
        self.max_attempts = check_integer("max_attempts", self.max_attempts, minimum=1)
        check_seconds("base_delay", self.base_delay)
        check_seconds("max_delay", self.max_delay)


DEFAULT_RETRY_POLICY = RetryPolicy()


def resolve_retry_policy(retry: Union[RetryPolicy, bool, None]) -> Optional[RetryPolicy]:
    """``None``/``True`` -> default policy (retries on by default); ``False`` -> disabled."""
    if retry is False:
        return None
    if retry is None or retry is True:
        return DEFAULT_RETRY_POLICY
    if not isinstance(retry, RetryPolicy):
        raise ValidationError("retry must be a RetryPolicy, True, False or None")
    return retry


def no_cookies() -> CookieJar:
    """A cookie jar that stores nothing, so one response can't affect a later request."""
    return CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))


def _is_retryable_status(status_code: int) -> bool:
    return status_code == 429 or status_code >= 500


_SECONDS_RE = re.compile(r"[0-9]+(?:\.[0-9]+)?")


def _parse_retry_after(retry_after: Optional[str]) -> Optional[float]:
    """Parses ``Retry-After`` as seconds or an HTTP date into a non-negative delay (seconds)."""
    if not retry_after:
        return None
    if _SECONDS_RE.fullmatch(retry_after.strip()):
        return float(retry_after)
    try:
        dt = parsedate_to_datetime(retry_after)
        if dt.tzinfo is None:  # HTTP dates are always GMT
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, dt.timestamp() - time.time())
    except (TypeError, ValueError, OverflowError, IndexError):
        return None


def _compute_delay(attempt: int, retry_after: Optional[str], policy: RetryPolicy) -> Optional[float]:
    """Delay before the next attempt: a parseable ``Retry-After`` is honored as given,
    otherwise exponential backoff capped at ``max_delay``. Returns ``None`` when
    ``Retry-After`` exceeds ``max_delay``, meaning "do not retry; raise now"."""
    retry_after_s = _parse_retry_after(retry_after)
    if retry_after_s is not None:
        return None if retry_after_s > policy.max_delay else retry_after_s
    return _backoff_delay(attempt, policy)


def _backoff_delay(attempt: int, policy: RetryPolicy) -> float:
    # The exponent is capped only to keep the float from overflowing.
    exponential = min(policy.max_delay, policy.base_delay * 2.0 ** min(attempt - 1, 64))
    return exponential * (0.5 + random.random() * 0.5) if policy.jitter else exponential


def _retry_delay(
    policy: Optional[RetryPolicy], attempt: int, max_attempts: int, response: httpx.Response
) -> Optional[float]:
    """Seconds to sleep before retrying ``response``, or ``None`` to stop and raise.

    ``None`` also covers a ``Retry-After`` beyond ``policy.max_delay``: the response is
    then raised as-is (``RateLimitError.retry_after`` / ``APIError.headers``) instead of
    sleeping for however long the server asked.
    """
    if not policy or attempt >= max_attempts or not _is_retryable_status(response.status_code):
        return None
    return _compute_delay(attempt, response.headers.get("retry-after"), policy)


def raise_for_status(response: httpx.Response, token: Optional[str] = None) -> None:
    """Raise the matching :class:`APIError` for a non-2xx response. ``token`` is
    scrubbed from the error."""
    if response.is_success:
        return
    status = response.status_code
    body = response.text
    headers = dict(response.headers)
    if status in (401, 403):
        raise AuthError(status, body, headers=headers, token=token)
    if status == 404:
        raise NotFoundError(status, body, headers=headers, token=token)
    if status == 429:
        raise RateLimitError(status, body, retry_after=response.headers.get("retry-after"), headers=headers, token=token)
    raise APIError(status, body, headers=headers, token=token)


def _build_kwargs(
    params: Optional[QueryParams],
    headers: Optional[Dict[str, str]],
    json: Optional[Any],
    content: Optional[Union[str, bytes]],
    data: Optional[Dict[str, Any]],
    timeout: Optional[float],
) -> Dict[str, Any]:
    kwargs: Dict[str, Any] = {}
    if params is not None:
        kwargs["params"] = params
    if headers is not None:
        # Encoded here because httpx only accepts ASCII in a ``str`` header value.
        kwargs["headers"] = {
            name: value.encode() if isinstance(value, str) else value for name, value in headers.items()
        }
    if json is not None:
        kwargs["json"] = json
    if content is not None:
        kwargs["content"] = content
    if data is not None:
        kwargs["data"] = data
    if timeout is not None:
        kwargs["timeout"] = check_timeout(timeout)
    return kwargs


def _build_request(
    http: Union[httpx.Client, httpx.AsyncClient], method: str, url: str, kwargs: Dict[str, Any], token: Optional[str]
) -> httpx.Request:
    problem: httpx.InvalidURL
    try:
        return http.build_request(method, url, **kwargs)
    except httpx.InvalidURL as exc:  # e.g. a parameter over httpx's length limit
        scrub_exception(exc, token)
        problem = exc
    raise ValidationError(f"the request URL is invalid: {problem}")


def _undecodable(response: httpx.Response, token: Optional[str]) -> httpx.Response:
    """Handle a body that doesn't match its ``Content-Encoding``. A success is useless
    without its body; an error is still classified by its status."""
    headers = {k: v for k, v in response.headers.items() if k.lower() not in ("content-encoding", "content-length")}
    if response.is_success:
        raise InvalidResponseError(
            response.status_code, "", "the response body could not be decompressed", headers=headers, token=token
        )
    return httpx.Response(response.status_code, headers=headers, content=b"", request=response.request)


def _send(
    http: httpx.Client, request: httpx.Request, send_kwargs: Dict[str, Any], stream: bool, token: Optional[str]
) -> httpx.Response:
    """One attempt. The body is read here, unless it is a success the caller streams, so
    that a body cut short counts as a transport failure like any other."""
    with redacting(token, request.url.host):
        try:
            response = http.send(request, stream=True, **send_kwargs)
            if stream and response.is_success:
                return response
            try:
                response.read()
                return response
            except httpx.DecodingError:
                pass
            finally:
                response.close()
        except Exception as exc:
            scrub_exception(exc, token)
            raise
    return _undecodable(response, token)


async def _send_async(
    http: httpx.AsyncClient, request: httpx.Request, send_kwargs: Dict[str, Any], stream: bool, token: Optional[str]
) -> httpx.Response:
    """Async twin of :func:`_send`."""
    with redacting(token, request.url.host):
        try:
            response = await http.send(request, stream=True, **send_kwargs)
            if stream and response.is_success:
                return response
            try:
                await response.aread()
                return response
            except httpx.DecodingError:
                pass
            finally:
                await response.aclose()
        except Exception as exc:
            scrub_exception(exc, token)
            raise
    return _undecodable(response, token)


def request(
    http: httpx.Client,
    retry_policy: Optional[RetryPolicy],
    method: str,
    url: str,
    *,
    params: Optional[QueryParams] = None,
    headers: Optional[Dict[str, str]] = None,
    json: Optional[Any] = None,
    content: Optional[Union[str, bytes]] = None,
    data: Optional[Dict[str, Any]] = None,
    timeout: Optional[float] = None,
    retryable: bool = True,
    follow_redirects: Optional[bool] = None,
    stream: bool = False,
    token: Optional[str] = None,
) -> httpx.Response:
    """Send a request, retrying on 429/5xx/connection errors per ``retry_policy``, then
    raise for a non-2xx status. The request is rebuilt fresh on each attempt so a
    request body is never resent from an already-consumed stream.

    With ``stream=True`` the response body is left unread on success (the caller
    must iterate it and call ``.close()``), but is still read before raising on a
    non-2xx status. ``token`` is removed from anything raised or logged.
    """
    kwargs = _build_kwargs(params, headers, json, content, data, timeout)
    send_kwargs: Dict[str, Any] = {} if follow_redirects is None else {"follow_redirects": follow_redirects}
    policy = retry_policy if retryable else None
    max_attempts = policy.max_attempts if policy else 1
    attempt = 1
    while True:
        req = _build_request(http, method, url, kwargs, token)
        try:
            response = _send(http, req, send_kwargs, stream, token)
        except httpx.TransportError:
            if policy and attempt < max_attempts:
                time.sleep(_backoff_delay(attempt, policy))
                attempt += 1
                continue
            raise
        delay = _retry_delay(policy, attempt, max_attempts, response)
        if delay is not None:
            time.sleep(delay)
            attempt += 1
            continue
        if response.is_success:
            return response
        raise_for_status(response, token)


async def request_async(
    http: httpx.AsyncClient,
    retry_policy: Optional[RetryPolicy],
    method: str,
    url: str,
    *,
    params: Optional[QueryParams] = None,
    headers: Optional[Dict[str, str]] = None,
    json: Optional[Any] = None,
    content: Optional[Union[str, bytes]] = None,
    data: Optional[Dict[str, Any]] = None,
    timeout: Optional[float] = None,
    retryable: bool = True,
    follow_redirects: Optional[bool] = None,
    stream: bool = False,
    token: Optional[str] = None,
) -> httpx.Response:
    """Async twin of :func:`request`."""
    kwargs = _build_kwargs(params, headers, json, content, data, timeout)
    send_kwargs: Dict[str, Any] = {} if follow_redirects is None else {"follow_redirects": follow_redirects}
    policy = retry_policy if retryable else None
    max_attempts = policy.max_attempts if policy else 1
    attempt = 1
    while True:
        req = _build_request(http, method, url, kwargs, token)
        try:
            response = await _send_async(http, req, send_kwargs, stream, token)
        except httpx.TransportError:
            if policy and attempt < max_attempts:
                await asyncio.sleep(_backoff_delay(attempt, policy))
                attempt += 1
                continue
            raise
        delay = _retry_delay(policy, attempt, max_attempts, response)
        if delay is not None:
            await asyncio.sleep(delay)
            attempt += 1
            continue
        if response.is_success:
            return response
        raise_for_status(response, token)
