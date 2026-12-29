"""LAW-11 to LAW-16: how calls fail, retry, end, and stay out of each other's way."""

import asyncio
import copy
import json
import re
import socket
import threading
import time
from contextlib import contextmanager
from email.utils import formatdate

import httpx
import pytest
from click.testing import CliRunner
from hypothesis import example, given, settings
from hypothesis import strategies as st
from laws_support import (
    ANSWER,
    CALLS,
    CHANGES,
    JOB,
    NO_WAIT,
    PAGE,
    QUESTION,
    READS,
    RETRIED,
    SENT_ONCE,
    TOKEN,
    ByteStream,
    delta,
    fake_clock,
    flavors,
    json_values,
    outcome,
    read,
    read_async,
    run,
    sse,
)

from diffbot import (
    APIError,
    AuthError,
    CrawlEvent,
    Diffbot,
    DiffbotAsync,
    DiffbotError,
    NotFoundError,
    RateLimitError,
    ResearchResult,
    RetryPolicy,
)
from diffbot import cli as diffbot_cli

NOW = 1_767_225_600  # 2026-01-01T00:00:00Z
MAX_DELAY = 5.0  # documented default of RetryPolicy

# A Retry-After header, and the wait in seconds it asks for (None: unusable).
retry_after_headers = st.one_of(
    st.just((None, None)),
    st.integers(0, 10).map(lambda s: (str(s), s)),
    st.integers(-100, 100).map(lambda s: (formatdate(NOW + s, usegmt=True), max(0, s))),
    st.sampled_from(
        ["soon", "-1", "nan", "inf", "1e9", "1_000", "", "Thu, 99 Foo 2026"]
    ).map(lambda h: (h, None)),
)
#: One attempt: a status with its Retry-After, or a transport failure.
attempts = st.one_of(
    st.tuples(st.integers(400, 599), retry_after_headers),
    st.sampled_from([200, 401, 403, 404, 408, 429, 500, 503]).flatmap(
        lambda status: st.tuples(st.just(status), retry_after_headers)
    ),
    st.sampled_from(
        [httpx.ConnectError, httpx.ReadTimeout, httpx.RemoteProtocolError]
    ).map(lambda error: (error, (None, None))),
)


def error_class(status):
    return {
        401: AuthError,
        403: AuthError,
        404: NotFoundError,
        429: RateLimitError,
    }.get(status, APIError)


def predict(history, max_attempts):
    """The state machine in the law's text. Returns the attempts used and, for each retry,
    the lowest and highest wait allowed."""
    waits = []
    for count, (result, (_, asked)) in enumerate(history, start=1):
        retryable = not isinstance(result, int) or result == 429 or result >= 500
        if (
            not retryable
            or count == max_attempts
            or (asked is not None and asked > MAX_DELAY)
        ):
            break
        waits.append((0, MAX_DELAY) if asked is None else (asked, float("inf")))
    return history[:count], waits


@given(
    flavor=flavors,
    call=st.sampled_from(sorted(RETRIED)),
    history=st.lists(attempts, min_size=6, max_size=6),
    max_attempts=st.sampled_from([None, 1, 2, 5]),
)
@example(
    flavor="sync", call="ask", history=[(503, (None, None))] * 6, max_attempts=None
)
@example(
    flavor="sync",
    call="dql",
    history=[(429, ("9" * 400, 10**400))] * 6,
    max_attempts=None,
)
def test_law_11_retries_and_the_final_error(flavor, call, history, max_attempts):
    """For every sequence of outcomes in one call: only 429, 5xx and transport failures are
    retried, at most the configured number of identical requests is sent (3 by default, 1
    with retries off), a retry waits at least ``Retry-After``, a longer one than the maximum
    delay fails at once, and the final error depends only on the last outcome. ``research``
    is deliberately sent once, so LAW-12's test covers it instead.

    Authority: LAW-11, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-11;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover exact delays, jitter, or state-changing calls (LAW-12).
    """
    make, body = RETRIED[call]
    sent = []

    def handler(request):
        sent.append(
            (request.method, str(request.url), request.headers.raw, request.content)
        )
        result, (header, _) = history[len(sent) - 1]
        if not isinstance(result, int):
            raise result("lost")
        headers = {"set-cookie": f"attempt={len(sent)}"}
        if header is not None:
            headers["retry-after"] = header
        return httpx.Response(
            result, headers=headers, content=body if result == 200 else b"no"
        )

    retry = {None: None, 1: False}.get(
        max_attempts, RetryPolicy(max_attempts=max_attempts or 3)
    )
    with fake_clock(NOW) as waits:
        result = outcome(run, flavor, handler, make, retry=retry)

    used, allowed_waits = predict(history, max_attempts or 3)
    assert len(sent) == len(used)
    assert all(request == sent[0] for request in sent)
    assert len(waits) == len(allowed_waits)
    assert all(low <= wait <= high for wait, (low, high) in zip(waits, allowed_waits))

    last, (header, _) = used[-1]
    if last == 200:
        assert not isinstance(result, Exception)
    elif isinstance(last, int):
        assert type(result) is error_class(last)
        assert result.status_code == last
        if last == 429:
            assert result.retry_after == header
    else:
        assert type(result) is last


CONFIRMED = CHANGES["crawl"][1]
bad_outcomes = st.one_of(
    st.integers(300, 599),
    st.sampled_from(
        [
            httpx.ConnectTimeout,
            httpx.ReadTimeout,
            httpx.ReadError,
            httpx.RemoteProtocolError,
        ]
    ),
    st.just("reported"),
    st.just("garbage"),
)


def respond(result, body=b"no"):
    if result == "reported":
        return httpx.Response(200, json={"errorCode": 500, "error": "no"})
    if result == "garbage":
        return httpx.Response(200, content=b"<html>")
    if isinstance(result, int):
        return httpx.Response(
            result,
            content=body,
            headers={"retry-after": "0", "location": "/v3/crawl?again=1"},
        )
    raise result("lost")


@given(
    flavor=flavors,
    call=st.sampled_from(sorted(SENT_ONCE)),
    result=bad_outcomes,
    retry=st.sampled_from(
        [
            None,
            True,
            False,
            NO_WAIT,
            RetryPolicy(max_attempts=5, base_delay=0, max_delay=9),
        ]
    ),
)
@example(flavor="sync", call="crawl", result=503, retry=None)
@example(flavor="async", call="crawl", result=httpx.ReadTimeout, retry=NO_WAIT)
@example(flavor="sync", call="research", result=503, retry=None)
def test_law_12_a_change_is_sent_at_most_once(flavor, call, result, retry):
    """For every call that creates or deletes something, every outcome including a timeout,
    429 or 5xx, and every retry policy, the request is sent at most once. ``research``
    changes nothing but is deliberately sent once too: a retry repeats the whole research.

    Authority: LAW-12, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-12;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover whether the change took effect.
    """
    sent = []

    def handler(request):
        sent.append(request)
        return respond(result)

    with fake_clock(NOW):
        error = outcome(run, flavor, handler, SENT_ONCE[call][0], retry=retry)
    assert isinstance(error, (DiffbotError, httpx.TransportError))
    assert len(sent) == 1


@given(
    flavor=flavors,
    failures=st.lists(st.sampled_from([429, 500, 503, httpx.ReadTimeout]), max_size=2),
)
@example(flavor="sync", failures=[503, httpx.ReadTimeout])
def test_law_12_polling_a_watched_crawl_is_a_read(flavor, failures):
    """For every watched crawl whose polling requests fail for a while, those requests are
    retried as reads, and the create request is still sent only once.

    Authority: LAW-12, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-12;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: a watched crawl has no overall time limit.
    """
    created, polls = [], []

    def handler(request):
        if "seeds" in request.url.params:
            created.append(request)
            return httpx.Response(200, content=CONFIRMED)
        if request.url.path.endswith("/data"):
            return httpx.Response(
                200, text="Url,Crawl Status\nhttps://a.example,Success\n"
            )
        polls.append(request)
        if len(polls) <= len(failures):
            return respond(failures[len(polls) - 1])
        return httpx.Response(200, json={"jobs": [JOB]})

    events = run(
        flavor,
        handler,
        lambda db: db.crawl(PAGE, job_name="job", watch=True, poll_interval=0),
    )
    assert len(created) == 1
    assert len(polls) == len(failures) + 1
    assert [event.event_type.value for event in events] == [
        "job_created",
        "url_processed",
    ]


@given(
    flavor=flavors,
    count=st.integers(1, 12),
    data=st.data(),
    workers=st.integers(1, 4),
    failure=st.sampled_from([400, httpx.ReadError]),
)
def test_law_13_a_failed_query_stops_the_rest_of_the_batch(
    flavor, count, data, workers, failure
):
    """For every parallel batch in which one query fails, the call fails, and once it has
    settled no further request is started. Queries that had not started are never sent.

    Authority: LAW-13, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-13;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: Diffbot may still work on queries that were already sent.
    """
    failing = data.draw(st.integers(0, count - 1))
    started = []

    def handler(request):
        index = int(json.loads(request.content)["query"])
        started.append(index)
        if index == failing:
            return respond(failure)
        return httpx.Response(200, json={"hits": index})

    queries = [{"query": str(index)} for index in range(count)]
    with pytest.raises((APIError, httpx.ReadError)):
        run(
            flavor,
            handler,
            lambda db: db.dql_parallel(queries, workers=workers),
            retry=False,
        )
    settled = list(started)
    time.sleep(0.002)
    assert started == settled
    if workers == 1:
        assert started == list(range(failing + 1))


@given(flavor=flavors, taken=st.integers(0, 3))
def test_law_13_closing_a_stream_early_releases_the_connection(flavor, taken):
    """For every point at which the caller closes an ``ask`` stream, its connection is
    released at once and no further request is sent.

    Authority: LAW-13, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-13;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: Diffbot may keep generating the answer.
    """
    stream = ByteStream([sse(delta(str(index))) for index in range(5)])
    sent = []

    def handler(request):
        sent.append(request)
        return httpx.Response(200, stream=stream)

    transport = httpx.MockTransport(handler)
    if flavor == "sync":
        answer = Diffbot(TOKEN, transport=transport).ask(QUESTION)
        assert [next(answer) for _ in range(taken)] == [
            str(index) for index in range(taken)
        ]
        answer.close()
    else:

        async def main():
            answer = DiffbotAsync(TOKEN, transport=transport).ask(QUESTION)
            assert [await answer.__anext__() for _ in range(taken)] == [
                str(index) for index in range(taken)
            ]
            await answer.aclose()
            assert stream.closed == bool(sent)

        asyncio.run(main())
    assert stream.closed == bool(sent) == (taken > 0)


@contextmanager
def stalling_server(reply):
    """A local server that answers each request with ``reply`` and then nothing more. Yields
    its URL and the list of requests received, one connection for each."""
    requests, connections = [], []
    listener = socket.create_server(("127.0.0.1", 0))

    def serve():
        while True:
            try:
                connection, _ = listener.accept()
            except OSError:
                return
            connections.append(connection)
            requests.append(connection.recv(65536))
            connection.sendall(reply)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{listener.getsockname()[1]}", requests
    finally:
        listener.shutdown(socket.SHUT_RDWR)
        listener.close()
        thread.join()
        for connection in connections:
            connection.close()


HEAD = (
    b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 1000\r\n\r\n"
)
STALLS = {
    "before the headers": b"",
    "before the body": HEAD,
    "in the body": HEAD + sse(delta("Par")),
}
BASES = ("api_base", "kg_base", "llm_base", "nlp_base")


@settings(max_examples=12)
@given(
    flavor=flavors,
    call=st.sampled_from(["dql", "ask", "crawl", "dql_parallel", "research"]),
    stall=st.sampled_from(sorted(STALLS)),
)
@example(flavor="async", call="ask", stall="in the body")
@example(flavor="sync", call="research", stall="in the body")
def test_law_13_a_stalled_server_ends_in_a_timeout(flavor, call, stall):
    """For every point at which the server stops responding, the call settles within the
    allowed attempts times the timeout, with an error recognizable as a timeout, and sends
    nothing afterwards.

    Authority: LAW-13, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-13;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: a Python timeout applies to each read, so a server that keeps sending slowly is
    not covered.
    """
    timeout, attempts_allowed = 0.05, 2
    policy = RetryPolicy(max_attempts=attempts_allowed, base_delay=0)
    with stalling_server(STALLS[stall]) as (url, requests):
        start = time.monotonic()
        options = {
            "timeout": timeout,
            "retry": policy,
            "transport": None,
            **dict.fromkeys(BASES, url),
        }
        make = CALLS[call][0]
        if call == "research":  # its default timeout is longer than the client's
            make = lambda db: db.research("q", timeout=timeout)
        error = outcome(run, flavor, None, make, **options)
        elapsed = time.monotonic() - start
        settled = len(requests)
        time.sleep(0.01)
        assert len(requests) == settled <= attempts_allowed
    assert isinstance(error, httpx.TimeoutException)
    assert elapsed < attempts_allowed * timeout + 2  # generous, for slow CI machines


@settings(max_examples=12)
@given(
    call=st.sampled_from(["dql", "ask", "dql_parallel", "crawl", "research"]),
    stall=st.sampled_from(sorted(STALLS)),
)
def test_law_13_cancelling_a_task_does_not_wait_for_the_server(call, stall):
    """For every asyncio call that is cancelled while the server stalls, the call settles
    without waiting for the server, and leaves no task behind.

    Authority: LAW-13, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-13;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: a synchronous call cannot be cancelled.
    """

    async def consume(db):
        result = CALLS[call][0](db)
        if hasattr(result, "__aiter__"):
            async for _ in result:
                pass
        else:
            await result

    async def main(url, requests):
        async with DiffbotAsync(TOKEN, timeout=60, **dict.fromkeys(BASES, url)) as db:
            task = asyncio.ensure_future(consume(db))
            while not requests:
                await asyncio.sleep(0.001)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(asyncio.shield(task), timeout=5)
            assert asyncio.all_tasks() == {asyncio.current_task()}

    with stalling_server(STALLS[stall]) as (url, requests):
        asyncio.run(main(url, requests))
        assert len(requests) == 1


def paths_in(value, path=()):
    """The path to every value inside a JSON document."""
    yield path
    items = (
        value.items()
        if isinstance(value, dict)
        else enumerate(value)
        if isinstance(value, list)
        else ()
    )
    for key, item in items:
        yield from paths_in(item, (*path, key))


@st.composite
def damaged(draw, document):
    """``document`` with the value at one path deleted, set to null or given another type."""
    document = copy.deepcopy(document)
    path = draw(st.sampled_from(list(paths_in(document))))
    replacement = draw(
        st.none()
        | st.sampled_from([0, 1, 1.5, True, "", "x", [], {}, [None], [1], {"a": None}])
    )
    if not path:
        return replacement
    parent = document
    for key in path[:-1]:
        parent = parent[key]
    if draw(st.booleans()):
        del parent[path[-1]]
    else:
        parent[path[-1]] = replacement
    return document


ENTITY = {
    "name": "Ada",
    "allTypes": [{"name": "Person"}],
    "id": "https://diffbot.com/entity/E1",
    "confidence": 0.9,
    "salience": 0.8,
    "sentiment": 0.1,
    "mentions": [{"beginOffset": 0, "endOffset": 3}],
}
RESULT = {
    "title": "t",
    "pageUrl": PAGE,
    "content": "c",
    "date": "Thu, 01 Jan 2026 00:00:00 GMT",
    "score": 0.9,
}
#: A complete valid response for each call that decodes JSON.
DOCUMENTS = {
    "extract": {"objects": [{"title": "t", "pageUrl": PAGE, "content": "c"}]},
    "dql": {"hits": 1, "results": 1, "data": [{"score": 1, "entity": {"name": "Ada"}}]},
    "ontology": {"types": {"Person": {"fields": {}}}},
    "web_search": {"timeMs": 3, "search_results": [RESULT]},
    "account": {"name": "n", "usage": [{"credits": 1}]},
    "entities": [{"entities": [ENTITY], "sentiment": 0.5}],
    "nlp": [{"entities": [ENTITY], "sentiment": 0.5}],
    "ask": {"choices": [{"delta": {"content": "Paris"}, "finish_reason": None}]},
    "ask_json": {"choices": [{"delta": {"content": '{"a": 1}'}}]},
    "research": {
        "choices": [
            {
                "delta": {"content": "Paris", "reasoning_content": "r"},
                "finish_reason": "stop",
            }
        ],
        "usage": {"total_tokens": 1},
    },
    "crawl_list_jobs": {"jobs": [{**JOB, "type": "crawl", "pageCrawlSuccesses": 1}]},
    "crawl_get_job": {"jobs": [JOB]},
    "crawl_download": [{"title": "t", "pageUrl": PAGE}],
    "crawl": {"response": "ok", "jobs": [JOB]},
    "crawl_delete_job": {"response": "ok"},
}
#: The documented type of each call's result, with iterators read into a list.
RESULT_TYPES = {
    **dict.fromkeys(["dql_csv", "ontology", "crawl_download_csv"], str),
    **dict.fromkeys(["dql_xlsx", "dql_raw"], bytes),
    **dict.fromkeys(
        ["extract", "dql", "web_search", "account", "entities", "nlp", "crawl_get_job"],
        dict,
    ),
    **dict.fromkeys(
        [
            "dql_jsonl",
            "dql_parallel",
            "crawl_list_jobs",
            "crawl_download",
            "ask",
            "crawl",
        ],
        list,
    ),
    "ask_json": object,
    "research": ResearchResult,
    "crawl_delete_job": type(None),
}
# Any JSON value under the names the SDK looks at.
KNOWN_NAMES = [
    "errorCode",
    "error",
    "message",
    "detail",
    "reasoning_content",
    "usage",
    "jobs",
    "choices",
    "delta",
    "content",
    "data",
    "types",
    "objects",
]
hostile_json = st.recursive(
    json_values,
    lambda children: (
        st.dictionaries(st.sampled_from(KNOWN_NAMES), children)
        | st.lists(children, max_size=2)
    ),
    max_leaves=6,
)


def encode(call, document):
    if call in ("ask", "ask_json", "research"):
        return sse(document)
    return json.dumps(document).encode()


@st.composite
def malformed(draw, call):
    """A 200 body for ``call``: damaged, cut short, arbitrary JSON or arbitrary bytes."""
    kind = draw(st.sampled_from(["damaged", "cut", "json", "bytes"]))
    if kind == "bytes":
        return draw(
            st.binary(max_size=60)
            | st.sampled_from([b"", b" ", b"<html>", b"[" * 100_000, b"data: "])
        )
    if kind == "json" or call not in DOCUMENTS:
        return encode(call, draw(hostile_json))
    if kind == "damaged":
        return encode(call, draw(damaged(DOCUMENTS[call])))
    body = encode(call, DOCUMENTS[call])
    return body[: draw(st.integers(0, len(body) - 1))]


@pytest.mark.parametrize("call", sorted(CALLS))
@given(flavor=flavors, data=st.data())
def test_law_14_a_malformed_200_gives_a_result_or_a_typed_error(call, flavor, data):
    """For every 200 body, the call returns a value of its documented shape or fails with a
    documented Diffbot error, never with an incidental ``TypeError``, ``KeyError``,
    ``AttributeError``, ``IndexError`` or bare JSON error.

    Authority: LAW-14, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-14;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover which bodies give a result and which an error. Fields the SDK
    does not read are passed through as they are.
    """
    body = data.draw(malformed(call))
    result = outcome(
        run, flavor, lambda request: httpx.Response(200, content=body), CALLS[call][0]
    )
    if isinstance(result, Exception):
        assert isinstance(result, DiffbotError)
    else:
        assert isinstance(result, RESULT_TYPES[call])
        if call == "ask":
            assert all(isinstance(piece, str) for piece in result)
        if call == "crawl":
            assert all(isinstance(event, CrawlEvent) for event in result)


@given(flavor=flavors, call=st.sampled_from(sorted(CALLS)), body=st.binary(max_size=20))
def test_law_14_a_body_that_cannot_be_decompressed_is_a_typed_error(flavor, call, body):
    """For every 200 body that does not match its ``Content-Encoding``, the call fails with a
    documented Diffbot error.

    Authority: LAW-14, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-14;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: covers gzip only.
    """

    def handler(request):
        return httpx.Response(
            200,
            headers={"content-encoding": "gzip"},
            stream=ByteStream([b"not gzip", body]),
        )

    assert isinstance(outcome(run, flavor, handler, CALLS[call][0]), DiffbotError)


#: Commands that turn a response into text, and the call whose response they show.
COMMANDS = {
    "extract": ["extract", PAGE],
    "web_search": ["web-search", "q"],
    "entities": ["entities", "Ada went home"],
    "crawl_list_jobs": ["crawl-list-jobs"],
    "dql": ["dql", "probe", "type:Person"],
}
FORMATS = {"web_search": ["list", "text", "json"], "entities": ["table", "dql", "json"]}


@pytest.mark.parametrize("call", sorted(COMMANDS))
@given(data=st.data())
def test_law_14_commands_format_a_malformed_200_or_report_an_error(data, call):
    """For every 200 body, a ``db`` command prints a result or reports an error, and never
    ends in an incidental language error while it formats the response.

    Authority: LAW-14, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-14;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover the wording of the output.
    """
    body = data.draw(malformed(call))
    formats = FORMATS.get(call)
    options = ["-f", data.draw(st.sampled_from(formats))] if formats else []
    client = Diffbot(
        TOKEN,
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=body)
        ),
    )
    with pytest.MonkeyPatch.context() as patch:
        for module in (diffbot_cli, diffbot_cli.dql, diffbot_cli.entities):
            patch.setattr(module, "get_client", lambda: client)
        result = CliRunner().invoke(diffbot_cli.main, [*COMMANDS[call], *options])
    assert result.exception is None or isinstance(result.exception, SystemExit)


#: For each call, a valid response with zero results and what it returns, and the same
#: response failing: reporting an error, or without the part the call promises.
NOTHING_FOUND = {
    "extract": (b'{"objects": []}', {"objects": []}, []),
    "dql": (b'{"hits": 0, "data": []}', {"hits": 0, "data": []}, []),
    "dql_csv": (b"name\n", "name\n", []),
    "dql_xlsx": (b"", b"", []),
    "dql_raw": (b'{"hits": 0}', b'{"hits": 0}', []),
    "dql_jsonl": (b"", [], []),
    "dql_parallel": (b'{"hits": 0}', [{"hits": 0}], []),
    "web_search": (b'{"search_results": []}', {"search_results": []}, []),
    "account": (b'{"usage": []}', {"usage": []}, []),
    "entities": (b'[{"entities": []}]', {"entities": []}, [b"[]"]),
    "nlp": (b'[{"entities": []}]', {"entities": []}, [b"[]"]),
    "ask": (
        ANSWER,
        ["Par", "is"],
        [b"", b"data: [DONE]\n\n", sse({"choices": []}), sse(delta("Par"))[:-9]],
    ),
    "research": (
        ANSWER,
        ResearchResult("Paris", raw=[delta("Par"), delta("is")]),
        [
            b"",
            b"data: [DONE]\n\n",
            sse({"choices": []}),
            sse(delta("Par"))[:-9],
            sse({"choices": [{"delta": {"reasoning_content": "r"}}]}),
        ],
    ),
    "crawl_list_jobs": (b'{"jobs": []}', [], [b"{}", b'{"jobs": null}', b""]),
    "crawl_get_job": (b'{"jobs": []}', {}, [b"{}", b'{"jobs": null}', b""]),
    "crawl_download": (b"[]", [], [b"{}"]),
    "crawl_download_csv": (b"Url\n", "Url\n", []),
    "crawl_delete_job": (b'{"response": "ok"}', None, [b"", b"<html>", b"{}", b"null"]),
}
reports = st.builds(
    lambda code, error: json.dumps({"errorCode": code, "error": error}).encode(),
    st.integers(1, 999) | st.sampled_from(["500", -1]),
    st.text(max_size=20),
)


@pytest.mark.parametrize("call", sorted(NOTHING_FOUND))
@settings(max_examples=20)
@given(flavor=flavors, report=reports, data=st.data())
def test_law_15_a_failure_is_not_an_empty_result(call, flavor, report, data):
    """For every 200 response that reports an error or lacks the part the call promises, the
    call fails. For every valid response with zero results, it succeeds and is empty.

    Authority: LAW-15, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-15;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: raw payloads (``dql``, ``web_search``, ``account``) need to fail only on a
    reported error. ``{}`` from ``crawl_get_job`` is a documented "not found".
    """
    empty, expected, incomplete = NOTHING_FOUND[call]
    failed = data.draw(st.sampled_from([report, *incomplete]))
    assert (
        run(flavor, lambda request: httpx.Response(200, content=empty), CALLS[call][0])
        == expected
    )
    result = outcome(
        run, flavor, lambda request: httpx.Response(200, content=failed), CALLS[call][0]
    )
    assert isinstance(result, DiffbotError)


@given(
    flavor=flavors,
    pieces=st.lists(st.text(min_size=1), max_size=3),
    failure=st.sampled_from(
        [
            sse({"error": {"message": "overloaded"}}),
            sse({"errorCode": 500, "error": "overloaded"}),
            b'event: error\ndata: {"detail": "overloaded"}\n\n',
            sse(delta("cut"))[:-8],
        ]
    ),
)
def test_law_15_an_error_in_a_stream_follows_the_partial_text(flavor, pieces, failure):
    """For every ``ask`` stream that reports an error or is cut inside an event, the call
    fails, after the text that was already streamed.

    Authority: LAW-15, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-15;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: a stream cut exactly between two events is not covered.
    """
    received = []
    body = b"".join(sse(delta(piece)) for piece in pieces) + failure

    def ask(db):
        if flavor == "sync":
            return (received.append(piece) for piece in db.ask(QUESTION))

        async def pieces_received():
            async for piece in db.ask(QUESTION):
                received.append(piece)

        return pieces_received()

    result = outcome(
        run, flavor, lambda request: httpx.Response(200, content=body), ask
    )
    assert isinstance(result, DiffbotError)
    assert received == pieces


@given(
    flavor=flavors,
    calls=st.lists(st.sampled_from(sorted(CALLS)), min_size=1, max_size=5),
)
@example(flavor="sync", calls=["extract", "extract"])
def test_law_16_a_shared_client_acts_like_a_new_one(flavor, calls):
    """For every sequence of calls on one client, each call sends the same request and
    returns the same result as it would on a new client, whatever cookies are set.

    Authority: LAW-16, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-16;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: connection reuse, retry jitter and closing the client are shared by design.
    """
    sent, turn = [], [""]  # the requests so far, and the call being made

    def handler(request):
        sent.append(
            (request.method, str(request.url), request.headers.raw, request.content)
        )
        cookie = f"count={len(sent)}; Domain=diffbot.com; Path=/"
        return httpx.Response(
            200, headers={"set-cookie": cookie}, content=CALLS[turn[0]][1]
        )

    def call_named(db, name):
        turn[0] = name
        return CALLS[name][0](db)

    def all_calls(db):
        if flavor == "sync":
            return [read(call_named(db, name)) for name in calls]

        async def in_order():
            return [await read_async(call_named(db, name)) for name in calls]

        return in_order()

    alone = [
        _comparable(run(flavor, handler, lambda db, name=name: call_named(db, name)))
        for name in calls
    ]
    sent_alone, sent[:] = list(sent), []
    assert [_comparable(result) for result in run(flavor, handler, all_calls)] == alone
    assert sent == sent_alone


def _comparable(result):
    """Leave out when a crawl event happened: that is not part of the response."""
    if isinstance(result, list) and result and isinstance(result[0], CrawlEvent):
        return [(event.event_type, event.details) for event in result]
    return result


@given(flavor=flavors, value=json_values)
def test_law_16_a_call_does_not_change_its_arguments(flavor, value):
    """For every call, its arguments are the same after it as before.

    Authority: LAW-16, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-16;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover arguments the caller changes while a call runs.
    """
    arguments = {
        "extra": {"view": value},
        "queries": [{"query": "a", "extra": {"view": value}}, {"query": "b"}],
        "messages": copy.deepcopy(QUESTION),
        "schema": {"type": "object", "x": value},
        "headers": ["A: 1", "B: 2"],
    }
    before = copy.deepcopy(arguments)
    calls = [
        lambda db: db.extract(PAGE, extra=arguments["extra"]),
        lambda db: db.dql("q", extra=arguments["extra"]),
        lambda db: db.dql_parallel(arguments["queries"]),
        lambda db: db.ask_json(arguments["messages"], arguments["schema"]),
        lambda db: db.research(messages=arguments["messages"]),
        lambda db: db.crawl(PAGE, custom_headers=arguments["headers"]),
    ]
    for call in calls:
        outcome(
            run, flavor, lambda request: httpx.Response(200, content=CONFIRMED), call
        )
    assert arguments == before


@given(flavor=flavors, count=st.integers(1, 20), workers=st.integers(1, 8))
def test_law_16_parallel_results_are_in_input_order(flavor, count, workers):
    """For every parallel batch, the results are in input order.

    Authority: LAW-16, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-16;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover the order in which requests are sent.
    """

    async def slow_first(request):
        index = int(json.loads(request.content)["query"])
        await asyncio.sleep(0.001 * (index % workers == 0))
        return httpx.Response(200, json={"hits": index})

    def handler(request):
        index = int(json.loads(request.content)["query"])
        time.sleep(0.001 * (index % workers == 0))
        return httpx.Response(200, json={"hits": index})

    queries = [{"query": str(index)} for index in range(count)]
    results = run(
        flavor,
        handler if flavor == "sync" else slow_first,
        lambda db: db.dql_parallel(queries, workers=workers),
    )
    assert results == [{"hits": index} for index in range(count)]


@given(flavor=flavors, count=st.integers(2, 10))
def test_law_16_default_job_names_are_different(flavor, count):
    """For every number of crawls started without a name, even in the same second, each one
    gets a different name.

    Authority: LAW-16, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-16;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover names the caller chooses.
    """
    names = []

    def handler(request):
        names.append(request.url.params["name"])
        return httpx.Response(200, content=CONFIRMED)

    for _ in range(count):
        run(flavor, handler, lambda db: db.crawl(PAGE))
    assert len(set(names)) == count
    assert all(re.fullmatch(r"[\w-]{1,30}", name) for name in names)  # the API's limit
