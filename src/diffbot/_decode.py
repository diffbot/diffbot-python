"""Decoding shared by every endpoint.

A 200 response either gives a value of the documented shape, or raises:
:class:`APIError` when the body reports an error, :class:`InvalidResponseError` when the
body can't be used. Only what the SDK itself reads is checked; everything else in a
payload is returned as the server sent it.
"""

import io
import json
from itertools import chain
from typing import (
    Any,
    AsyncIterator,
    Dict,
    Iterable,
    Iterator,
    List,
    NoReturn,
    Optional,
)

import httpx

from .errors import APIError, InvalidResponseError


def reported_error(data: Any) -> bool:
    """Whether a JSON body says the call failed: a non-zero ``errorCode``, or an ``error``."""
    if not isinstance(data, dict):
        return False
    return data.get("errorCode") not in (None, 0, "", "0") or bool(data.get("error"))


def error_text(data: Dict[str, Any]) -> str:
    """The server's description of a reported error, or ``""``."""
    error = data.get("error") or data.get("message")
    if isinstance(error, dict):
        error = error.get("message") or error
    return error if isinstance(error, str) else json.dumps(error) if error else ""


def raise_api_error(
    response: httpx.Response, token: str, body: Optional[str] = None
) -> NoReturn:
    """Raise the error a 200 body reports, keeping the real status and headers."""
    text = response.text if body is None else body
    raise APIError(
        response.status_code, text, headers=dict(response.headers), token=token
    )


def raise_invalid(
    response: httpx.Response, reason: str, token: str, body: Optional[str] = None
) -> NoReturn:
    text = response.text if body is None else body
    raise InvalidResponseError(
        response.status_code, text, reason, headers=dict(response.headers), token=token
    )


def _loads(raw: bytes) -> Any:
    """``json.loads`` with one exception type. JSON is decoded from bytes: it is UTF-8
    whatever charset the headers claim."""
    try:
        return json.loads(raw)
    except RecursionError:
        pass
    raise ValueError("JSON is nested too deeply")


def load_json(response: httpx.Response, token: str) -> Any:
    """The body as JSON, without looking at what it holds."""
    try:
        return _loads(response.content)
    except ValueError:
        pass
    raise_invalid(response, "the response is not valid JSON", token)


def json_object(response: httpx.Response, token: str) -> Dict[str, Any]:
    """The body as a JSON object that doesn't report an error."""
    data = load_json(response, token)
    if reported_error(data):
        raise_api_error(response, token)
    if not isinstance(data, dict):
        raise_invalid(response, "the response is not a JSON object", token)
    return data


def json_document(response: httpx.Response, token: str) -> Dict[str, Any]:
    """The first document of an NLP response, which is a list with one entry per document."""
    data = load_json(response, token)
    document = data[0] if isinstance(data, list) and data else data
    if reported_error(document):
        raise_api_error(response, token)
    if not isinstance(document, dict):
        raise_invalid(response, "the response has no document", token)
    return document


def find_reported_error(content: bytes) -> Optional[Dict[str, Any]]:
    """The JSON error object sent in place of a CSV, spreadsheet or raw body, if any."""
    if not content.lstrip().startswith(b"{") or b'"error' not in content:
        return None
    try:
        data = _loads(content)
    except ValueError:
        return None
    return data if reported_error(data) else None


def passthrough(response: httpx.Response, token: str) -> httpx.Response:
    """Return ``response``, whose body is handed over undecoded, unless it reports an error."""
    if find_reported_error(response.content) is not None:
        raise_api_error(response, token)
    return response


def _json_lines(response: httpx.Response, token: str) -> Iterator[Any]:
    # Only "\n" ends a record. ``str.splitlines`` would also split at characters such as
    # U+2028, which JSON allows inside a string.
    for line in io.BytesIO(response.content):
        if not line.strip():
            continue
        record: Any = None
        valid = True
        try:
            record = _loads(line)
        except ValueError:
            valid = False
        if not valid:
            raise_invalid(
                response,
                "a line of the response is not valid JSON",
                token,
                line.decode("utf-8", "replace"),
            )
        if reported_error(record):
            raise_api_error(response, token, line.decode("utf-8", "replace"))
        yield record


def json_lines(response: httpx.Response, token: str) -> Iterator[Any]:
    """Decode JSON Lines lazily. The first record is decoded right away, so that an error
    sent instead of records fails the call itself."""
    records = _json_lines(response, token)
    first = next(records, records)
    return records if first is records else chain([first], records)


async def as_async(items: Iterable[Any]) -> AsyncIterator[Any]:
    for item in items:
        yield item


class AnswerDecoder:
    """Turns the bytes of an ``ask`` event stream into the answer's text.

    Feed it the body in chunks of any size, then call :meth:`finish`. An error event, a
    malformed event or a stream without any answer raises.
    """

    def __init__(self, response: httpx.Response, token: str):
        self._response = response
        self._token = token
        self._pending: List[bytes] = []  # an unfinished line
        self._event = b""
        self._answered = False
        self.done = False

    def feed(self, data: bytes) -> Iterator[str]:
        *lines, rest = data.split(b"\n")
        for line in lines:
            line = b"".join(self._pending) + line
            self._pending = []
            text = self._decode_line(line)
            if text:
                self._answered = True
                yield text
            if self.done:
                return
        self._pending.append(rest)

    def finish(self) -> Iterator[str]:
        """Decode a last line without a line break, then check that there was an answer."""
        if not self.done:
            yield from self.feed(b"\n")
        if not self._answered:
            self._invalid("the stream ended without an answer", b"")

    def _invalid(self, reason: str, payload: bytes) -> NoReturn:
        raise_invalid(
            self._response, reason, self._token, payload.decode("utf-8", "replace")
        )

    def _decode_line(self, line: bytes) -> Optional[str]:
        line = line.strip()
        if not line:
            self._event = b""
            return None
        if line.startswith(b"event:"):
            self._event = line[len(b"event:") :].strip()
            return None
        if line.startswith((b":", b"id:", b"retry:")):
            return None
        # A line without the prefix is a body that isn't an event stream, e.g. a JSON error.
        payload = line[len(b"data:") :].strip() if line.startswith(b"data:") else line
        if payload == b"[DONE]":
            self.done = True
            return None
        if self._event == b"error":
            raise_api_error(
                self._response, self._token, payload.decode("utf-8", "replace")
            )
        return self._decode_chunk(payload) if payload else None

    def _decode_chunk(self, payload: bytes) -> Optional[str]:
        return self._read_chunk(self._load_chunk(payload), payload)

    def _load_chunk(self, payload: bytes) -> Any:
        """The event's JSON, or ``None`` if it isn't JSON. A reported error raises."""
        chunk: Any = None
        try:
            chunk = _loads(payload)
        except ValueError:
            pass
        if reported_error(chunk) or (
            isinstance(chunk, dict) and chunk.get("object") == "error"
        ):
            raise_api_error(
                self._response, self._token, payload.decode("utf-8", "replace")
            )
        return chunk

    def _read_chunk(self, chunk: Any, payload: bytes) -> Optional[str]:
        """The event's answer text, if any. A malformed event raises."""
        # Null and absent members mean "no text in this event"; other types are malformed.
        if isinstance(chunk, dict):
            choices = chunk.get("choices")
            if choices is None or choices == []:
                return None
            choice = choices[0] if isinstance(choices, list) else None
            if isinstance(choice, dict):
                if choice.get("finish_reason") == "error":
                    raise_api_error(
                        self._response, self._token, payload.decode("utf-8", "replace")
                    )
                delta = choice.get("delta")
                content = delta.get("content") if isinstance(delta, dict) else delta
                if content is None or (
                    isinstance(content, str) and isinstance(delta, dict)
                ):
                    return content
        self._invalid("the stream holds a malformed event", payload)


class ResearchDecoder(AnswerDecoder):
    """An :class:`AnswerDecoder` that also collects what ``research`` returns besides the
    answer, and that ends at ``finish_reason: "stop"`` (Search Agent sends no ``[DONE]``)."""

    def __init__(self, response: httpx.Response, token: str):
        super().__init__(response, token)
        self.chunks: List[Dict[str, Any]] = []
        self.reasoning: List[str] = []
        self.usage: Optional[Dict[str, Any]] = None

    def _read_chunk(self, chunk: Any, payload: bytes) -> Optional[str]:
        # Search Agent reports errors as {"detail": ...}.
        if isinstance(chunk, dict) and chunk.get("detail") and not chunk.get("choices"):
            raise_api_error(self._response, self._token, payload.decode("utf-8", "replace"))
        content = super()._read_chunk(chunk, payload)  # rejects a malformed event
        self.chunks.append(chunk)
        if isinstance(chunk.get("usage"), dict):
            self.usage = chunk["usage"]
        choice = (chunk.get("choices") or [{}])[0]
        delta = choice.get("delta")
        reasoning = delta.get("reasoning_content") if isinstance(delta, dict) else None
        if isinstance(reasoning, str):
            self.reasoning.append(reasoning)
        if choice.get("finish_reason") == "stop":
            self.done = True
        return content
