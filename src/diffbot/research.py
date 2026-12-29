"""Diffbot Search Agent: research a question and return a cited Markdown answer.

The request always streams, so that the connection isn't silent for the minutes a broad
question can take; the events are assembled into one :class:`ResearchResult`.
"""

import re
from typing import TYPE_CHECKING, Any, Dict, List, Optional

import httpx

from ._decode import ResearchDecoder
from .ask import _stream_error
from .errors import ValidationError
from .types import ChatMessage, ResearchResult, ResearchSource

if TYPE_CHECKING:
    from .client import Diffbot, DiffbotAsync

MODEL = "diffbot-search-agent"

#: Default timeout in seconds, unless the client's own is longer.
RESEARCH_TIMEOUT = 600.0

_SOURCES_HEADING = re.compile(r"^\*\*Sources\*\*[ \t\r]*$", re.MULTILINE)
# ``1. **[Title](URL)** · domain``. Indented lines are notes about the source above. The
# title ends at the first ``](http``, so another link on the line isn't taken for it and
# matching takes linear time.
_SOURCE = re.compile(
    r"^([0-9]{1,4})\.[ \t]+(?:\*\*)?\[((?:(?!\]\(https?://).)+)\]\((https?://\S+)\)(?:\*\*)?"
    r"(?:[ \t]*·[ \t]*(\S+))?",
    re.MULTILINE,
)


def parse_sources(answer: str) -> List[ResearchSource]:
    """The entries of the answer's last ``**Sources**`` list, or ``[]``."""
    headings = list(_SOURCES_HEADING.finditer(answer))
    if not headings:
        return []
    return [
        ResearchSource(index=int(index), title=title, url=url, domain=domain)
        for index, title, url, domain in (
            match.groups() for match in _SOURCE.finditer(answer, headings[-1].end())
        )
    ]


def _build_messages(
    query: Optional[str], messages: Optional[List[ChatMessage]]
) -> List[ChatMessage]:
    if (query is None) == (messages is None):
        raise ValidationError("pass either query or messages, and not both")
    if messages is not None:
        if not isinstance(messages, (list, tuple)) or not messages:
            raise ValidationError("messages must be a non-empty list")
        return list(messages)
    if not isinstance(query, str) or not query.strip():
        raise ValidationError("query must be a non-blank string")
    return [{"role": "user", "content": query}]


def _request_options(
    client: Any,
    query: Optional[str],
    messages: Optional[List[ChatMessage]],
    timeout: Optional[float],
) -> Dict[str, Any]:
    """The keyword arguments of the one request a research call sends."""
    body: Dict[str, Any] = {
        "model": MODEL,
        "messages": _build_messages(query, messages),
        "stream": True,
    }
    if timeout is None:
        client_timeout = client._http.timeout.read
        # A client without a read timeout keeps having none.
        if client_timeout is not None and client_timeout < RESEARCH_TIMEOUT:
            timeout = RESEARCH_TIMEOUT
    return {
        "headers": {"Authorization": f"Bearer {client.token}"},
        "json": body,
        "timeout": timeout,
        # A retry would start the whole research again.
        "retryable": False,
        "stream": True,
    }


def _result(answer: List[str], decoder: ResearchDecoder) -> ResearchResult:
    text = "".join(answer)
    return ResearchResult(
        answer=text,
        sources=parse_sources(text),
        reasoning="".join(decoder.reasoning) or None,
        usage=decoder.usage,
        raw=decoder.chunks,
    )


def research(
    client: "Diffbot",
    query: Optional[str] = None,
    *,
    messages: Optional[List[ChatMessage]] = None,
    timeout: Optional[float] = None,
) -> ResearchResult:
    options = _request_options(client, query, messages, timeout)
    response = client.request("POST", client.search_agent_url, **options)
    decoder = ResearchDecoder(response, client.token)
    answer: List[str] = []
    try:
        for data in response.iter_bytes():
            answer.extend(decoder.feed(data))
            if decoder.done:
                break
        answer.extend(decoder.finish())
    except httpx.HTTPError as exc:
        raise _stream_error(exc, response, client.token)
    finally:
        response.close()
    return _result(answer, decoder)


async def research_async(
    client: "DiffbotAsync",
    query: Optional[str] = None,
    *,
    messages: Optional[List[ChatMessage]] = None,
    timeout: Optional[float] = None,
) -> ResearchResult:
    options = _request_options(client, query, messages, timeout)
    response = await client.request("POST", client.search_agent_url, **options)
    decoder = ResearchDecoder(response, client.token)
    answer: List[str] = []
    try:
        async for data in response.aiter_bytes():
            answer.extend(decoder.feed(data))
            if decoder.done:
                break
        answer.extend(decoder.finish())
    except httpx.HTTPError as exc:
        raise _stream_error(exc, response, client.token)
    finally:
        await response.aclose()
    return _result(answer, decoder)
