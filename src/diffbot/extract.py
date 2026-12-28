"""Diffbot Analyze API: extract structured content from a URL."""

import re
from typing import TYPE_CHECKING, Any, Dict, Mapping, Optional

import httpx

if TYPE_CHECKING:
    from .client import Diffbot, DiffbotAsync

from ._decode import error_text, load_json, raise_invalid, reported_error
from ._numbers import check_finite, check_integer, check_number
from ._url import validate_extract_url
from .errors import ExtractionError, ValidationError

#: Keyword options -> wire parameter names. ``fields``/``natural_language`` take a
#: sequence and are comma-joined; everything else is sent as-is.
_OPTION_WIRE: Dict[str, str] = {
    "timeout": "timeout",
    "mode": "mode",
    "fields": "fields",
    "fallback": "fallback",
    "discussion": "discussion",
    "paging": "paging",
    "max_pages": "maxPages",
    "natural_language": "naturalLanguage",
    "summary_num_sentences": "summaryNumSentences",
    "max_tags": "maxTags",
    "tag_confidence": "tagConfidence",
    "category_confidence": "categoryConfidence",
    "use_proxy": "useProxy",
}
_COMMA_JOINED = ("fields", "natural_language")
#: Wire names a caller may not smuggle in through ``extra`` (named options win).
_RESERVED_WIRE = {"token", "url"} | set(_OPTION_WIRE.values())

#: Built-in and custom APIs are one path segment under ``/v3``.
_API_NAME_RE = re.compile(r"[A-Za-z0-9_-]{1,100}")
#: Endpoints next to the Extract APIs that ``extract()`` must never reach.
_NOT_EXTRACT_APIS = frozenset({"crawl", "bulk", "custom", "account", "search"})

_MAX_TIMEOUT_MS = 2**31 - 1

#: The server-side fetch timeout (ms) when the caller doesn't set one.
DEFAULT_EXTRACT_TIMEOUT_MS = 30000
#: Headroom the transport timeout keeps over the server-side one so the client
#: doesn't abort before the server has a chance to answer.
TRANSPORT_TIMEOUT_MARGIN_S = 10.0


def _api_url(client: Any, api: str) -> str:
    if not isinstance(api, str) or not _API_NAME_RE.fullmatch(api) or api.lower() in _NOT_EXTRACT_APIS:
        raise ValidationError(
            "api must be an Extract API name: 1-100 letters, digits, '-' or '_', and not "
            + ", ".join(sorted(_NOT_EXTRACT_APIS))
        )
    return f"{client.analyze_url}/{api}"


def _page_url(client: Any, url: str, options: Dict[str, Any]) -> str:
    """Validate ``url``. Removes the client-side switch from ``options``: it isn't sent."""
    allow_private_urls = options.pop("allow_private_urls", None)
    if allow_private_urls is None:
        allow_private_urls = client.allow_private_urls
    return validate_extract_url(url, allow_private_urls=allow_private_urls)


def _check_option(name: str, value: Any) -> Any:
    """Reject a number outside the option's documented range."""
    if name == "timeout":
        return check_integer(name, value, minimum=1, maximum=_MAX_TIMEOUT_MS)
    if name == "summary_num_sentences" or (name == "max_pages" and value != "all"):
        return check_integer(name, value, minimum=1)
    if name == "max_tags":
        return check_integer(name, value, minimum=0)
    if name in ("tag_confidence", "category_confidence"):
        return check_number(name, value, minimum=0, maximum=1)
    return value


def _build_params(client: Any, url: str, fmt: str, options: Mapping[str, Any]) -> Dict[str, Any]:
    unknown = sorted(set(options) - set(_OPTION_WIRE) - {"extra"})
    if unknown:
        raise TypeError(f"extract() got unexpected keyword argument(s): {', '.join(unknown)}")
    params: Dict[str, Any] = {"token": client.token, "url": url, "timeout": DEFAULT_EXTRACT_TIMEOUT_MS}
    # An explicit ``mode`` overrides the markdown -> llm mapping.
    if fmt == "markdown":
        params["mode"] = "llm"
    for name, value in options.items():
        if name == "extra" or value is None:
            continue
        if name in _COMMA_JOINED and not isinstance(value, str):
            value = ",".join(value)
        params[_OPTION_WIRE[name]] = _check_option(name, value)
    extra = options.get("extra")
    if extra:
        reserved = {wire.lower() for wire in _RESERVED_WIRE}
        clash = sorted(str(name) for name in extra if str(name).lower() in reserved)
        if clash:
            raise ValidationError(
                f"extra may not set {', '.join(clash)}: use the named option instead (token/url are set by the SDK)"
            )
        check_finite("extra", extra)
        params.update(extra)
    return params


def _transport_timeout(client: Any, options: Mapping[str, Any]) -> Optional[float]:
    """Per-call transport timeout (seconds), or ``None`` to keep the client's.

    Only raised, never lowered: a caller-set server-side ``timeout`` (ms) needs the
    transport to wait at least that long plus a margin. A client configured with no
    read timeout is left alone.
    """
    timeout_ms = options.get("timeout")
    if timeout_ms is None:
        return None
    client_read = client._http.timeout.read
    needed = timeout_ms / 1000 + TRANSPORT_TIMEOUT_MARGIN_S
    if client_read is not None and needed > client_read:
        return needed
    return None


def _parse_response(client: Any, response: httpx.Response) -> Dict[str, Any]:
    # A missing ``objects`` list is not a failure: Analyze leaves it out for pages of type
    # "other", and Custom APIs define their own shape.
    data = load_json(response, client.token)
    if reported_error(data):
        code = data.get("errorCode")
        raise ExtractionError(code if isinstance(code, (int, str)) else 0, error_text(data), token=client.token)
    if not isinstance(data, dict):
        raise_invalid(response, "the response is not a JSON object", client.token)
    return data


# The public, per-API overloaded signatures live on ``Diffbot.extract`` /
# ``DiffbotAsync.extract``; these shared implementations return ``Any``.
def extract(client: "Diffbot", url: str, api: str = "analyze", fmt: str = "markdown", **options: Any) -> Any:
    url = _page_url(client, url, options)
    response = client.request(
        "GET",
        _api_url(client, api),
        params=_build_params(client, url, fmt, options),
        timeout=_transport_timeout(client, options),
    )
    return _parse_response(client, response)


async def extract_async(
    client: "DiffbotAsync", url: str, api: str = "analyze", fmt: str = "markdown", **options: Any
) -> Any:
    url = _page_url(client, url, options)
    response = await client.request(
        "GET",
        _api_url(client, api),
        params=_build_params(client, url, fmt, options),
        timeout=_transport_timeout(client, options),
    )
    return _parse_response(client, response)
