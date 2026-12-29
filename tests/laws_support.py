"""Shared pieces of the law tests: offline clients, simulated servers and strategies.

The laws are in diffbot/diffbot-dev-docs, docs/conventions/sdk-integration-laws.md. Each
test cites the one it checks, and takes its expected result from the law's text.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Iterator
from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any, Callable
from unittest import mock

import httpx
from hypothesis import settings
from hypothesis import strategies as st

from diffbot import Diffbot, DiffbotAsync, RetryPolicy

# No deadline: the first example of a test pays for imports, and CI machines are slow.
settings.register_profile("laws", deadline=None, max_examples=60)
settings.load_profile("laws")

TOKEN = "law-test-token-0123456789abcdef"
PAGE = "https://example.com/page"
QUESTION = [{"role": "user", "content": "hi"}]
NO_WAIT = RetryPolicy(base_delay=0, max_delay=0)
JOB = {"name": "job", "jobStatus": {"status": 9, "message": "done"}}
CREATED = {"response": "Successfully added urls for spidering.", "jobs": [JOB]}

flavors = st.sampled_from(["sync", "async"])


def sse(*events: Any) -> bytes:
    """An event stream with one ``data:`` line per JSON value."""
    return b"".join(
        b"data: " + json.dumps(event).encode() + b"\n\n" for event in events
    )


def delta(text: Any) -> dict[str, Any]:
    return {"choices": [{"delta": {"content": text}}]}


ANSWER = sse(delta("Par"), delta("is")) + b"data: [DONE]\n\n"

#: Every public call that reads, with a 200 body it accepts.
READS: dict[str, Any] = {
    "extract": (lambda db: db.extract(PAGE), b'{"objects": [{"title": "t"}]}'),
    "dql": (lambda db: db.dql("type:Person"), b'{"hits": 1, "data": [{"entity": {}}]}'),
    "dql_csv": (lambda db: db.dql("type:Person", format="csv"), b"name\nAda\n"),
    "dql_xlsx": (lambda db: db.dql("type:Person", format="xlsx"), b"PK\x03\x04"),
    "dql_jsonl": (
        lambda db: db.dql("type:Person", format="jsonl"),
        b'{"score": 1}\n{"score": 2}\n',
    ),
    "dql_raw": (lambda db: db.dql("type:Person", raw=True), b'{"hits": 1}'),
    "dql_parallel": (
        lambda db: db.dql_parallel([{"query": "a"}]),
        b'{"hits": 1, "data": []}',
    ),
    "ontology": (lambda db: db.dql_fetch_ontology_text(), b'{"types": {}}'),
    "web_search": (
        lambda db: db.web_search("q"),
        b'{"search_results": [{"title": "t"}]}',
    ),
    "account": (lambda db: db.account(), b'{"name": "n", "usage": []}'),
    "entities": (lambda db: db.entities("text"), b'[{"entities": [], "sentiment": 0}]'),
    "nlp": (lambda db: db.nlp("text"), b'[{"entities": [], "sentiment": 0}]'),
    "ask": (lambda db: db.ask(QUESTION), ANSWER),
    "ask_json": (lambda db: db.ask_json(QUESTION), sse(delta('{"a": 1}'))),
    "research": (lambda db: db.research("q"), ANSWER),
    "crawl_list_jobs": (
        lambda db: db.crawl_list_jobs(),
        json.dumps({"jobs": [JOB]}).encode(),
    ),
    "crawl_get_job": (
        lambda db: db.crawl_get_job("job"),
        json.dumps({"jobs": [JOB]}).encode(),
    ),
    "crawl_download": (lambda db: db.crawl_download("job"), b'[{"title": "t"}]'),
    "crawl_download_csv": (
        lambda db: db.crawl_download("job", format="csv"),
        b"Url\nhttps://a.example\n",
    ),
}

#: Every public call that changes something at Diffbot.
CHANGES: dict[str, Any] = {
    "crawl": (lambda db: db.crawl(PAGE, job_name="job"), json.dumps(CREATED).encode()),
    "crawl_delete_job": (
        lambda db: db.crawl_delete_job("job"),
        b'{"response": "Successfully deleted job."}',
    ),
}

CALLS: dict[str, Any] = {**READS, **CHANGES}

#: Calls that are retried on a transient failure.
RETRIED: dict[str, Any] = {k: v for k, v in READS.items() if k != "research"}
#: Calls sent only once: changes, and research, which is slow and costly to repeat.
SENT_ONCE: dict[str, Any] = {**CHANGES, "research": READS["research"]}


def read(result: Any) -> Any:
    """``result``, or a list of its items if it is an iterator."""
    return list(result) if isinstance(result, Iterator) else result


async def read_async(result: Any) -> Any:
    """The async twin of :func:`read`. Also awaits ``result``."""
    if isinstance(result, Awaitable):
        result = await result
    if isinstance(result, AsyncIterator):
        result = [item async for item in result]
    return result


def run(
    flavor: str, handler: Callable[..., Any], call: Callable[[Any], Any], **options: Any
) -> Any:
    """Make ``call`` on a new sync or async client whose requests go to ``handler``. An
    iterator result is read to its end."""
    options = {
        "token": TOKEN,
        "retry": NO_WAIT,
        "transport": httpx.MockTransport(handler),
        **options,
    }
    if flavor == "sync":
        with Diffbot(**options) as db:
            return read(call(db))

    async def main() -> Any:
        async with DiffbotAsync(**options) as db:
            return await read_async(call(db))

    return asyncio.run(main())


def outcome(function: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """What ``function`` returns, or the exception it raises."""
    try:
        return function(*args, **kwargs)
    except Exception as exc:
        return exc


class Recorder:
    """A server that answers every request with the same 200 body and keeps the requests."""

    def __init__(self, body: bytes = b"{}", **response: Any):
        self.body = body
        self.response = response
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(200, content=self.body, **self.response)


class ByteStream(httpx.SyncByteStream, httpx.AsyncByteStream):
    """A response body that arrives in the given chunks, and notes when it is closed. An
    exception in place of a chunk is raised."""

    def __init__(self, chunks: list[Any]):
        self.chunks = chunks
        self.closed = False

    def __iter__(self) -> Iterator[bytes]:
        for chunk in self.chunks:
            if isinstance(chunk, Exception):
                raise chunk
            yield chunk

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self:
            yield chunk

    def close(self) -> None:
        self.closed = True

    async def aclose(self) -> None:
        self.closed = True


@contextmanager
def fake_clock(now: float) -> Iterator[list[float]]:
    """Freeze the clock of the retry logic. Yields the list of waits it asks for."""
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    with (
        mock.patch(
            "diffbot._transport.time",
            SimpleNamespace(time=lambda: now, sleep=waits.append),
        ),
        mock.patch("diffbot._transport.asyncio", SimpleNamespace(sleep=sleep)),
    ):
        yield waits


@st.composite
def split_bytes(draw: Any, data: bytes) -> list[bytes]:
    """``data`` cut at arbitrary points, including inside a UTF-8 character."""
    cuts = sorted(draw(st.sets(st.integers(0, len(data)), max_size=8)))
    return [data[start:end] for start, end in zip([0, *cuts], [*cuts, len(data)])]


json_values = st.recursive(
    st.none()
    | st.booleans()
    | st.integers()
    | st.floats(allow_nan=False, allow_infinity=False)
    | st.text(max_size=20),
    lambda children: (
        st.lists(children, max_size=4)
        | st.dictionaries(st.text(max_size=10), children, max_size=4)
    ),
    max_leaves=12,
)
