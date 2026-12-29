"""``research`` (Diffbot Search Agent) against a mocked server."""

import json
import time

import httpx
import pytest
from click.testing import CliRunner

import diffbot.cli as cli
from diffbot import (
    APIError,
    AuthError,
    Diffbot,
    DiffbotAsync,
    InvalidResponseError,
    RateLimitError,
    ResearchResult,
    ResearchSource,
    RetryPolicy,
    ValidationError,
)
from diffbot.research import parse_sources

ANSWER = (
    "**Emmerson Mnangagwa** is the President of Zimbabwe.[1][2]\n\n"
    "**Sources**\n\n"
    "1. **[President of Zimbabwe](https://en.wikipedia.org/wiki/President_of_Zimbabwe)**"
    " · en.wikipedia.org  \n"
    "   incumbent since 24 November 2017\n"
)
EAGER = RetryPolicy(max_attempts=3, base_delay=0)

TOKEN = "research-test-token-0123456789"

flavors = pytest.mark.parametrize("flavor", ["sync", "async"])


def chunk(delta, finish_reason=None, **extra):
    choice = {"index": 0, "delta": delta, "finish_reason": finish_reason}
    return {"object": "chat.completion.chunk", "choices": [choice], **extra}


ROLE = chunk({"role": "assistant", "content": ""})
TRACE = [
    chunk({"content": None, "reasoning_content": "Searching: president. "}),
    chunk({"content": None, "reasoning_content": "Adding citations."}),
]
STOP = chunk({}, "stop")


def answered(text=ANSWER):
    return chunk({"content": text})


def sse(*events):
    return b"".join(b"data: " + json.dumps(event).encode() + b"\n\n" for event in events)


BODY = sse(ROLE, *TRACE, answered(), STOP)


class Server:
    """Answers every request the same way and keeps the requests."""

    def __init__(self, status=200, *, error=None, **response):
        self.status = status
        self.error = error
        self.response = response or {"content": BODY}
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        if self.error:
            raise self.error("lost")
        return httpx.Response(self.status, **self.response)


class Stream(httpx.SyncByteStream, httpx.AsyncByteStream):
    """A body sent in chunks. An exception in place of a chunk is raised."""

    def __init__(self, *chunks):
        self.chunks = chunks
        self.closed = False

    def __iter__(self):
        for item in self.chunks:
            if isinstance(item, Exception):
                raise item
            yield item

    async def __aiter__(self):
        for item in self:
            yield item

    def close(self):
        self.closed = True

    async def aclose(self):
        self.closed = True


async def research(flavor, server, *args, client=None, **kwargs):
    """``research`` on a new client of either flavor. ``client`` holds client options."""
    options = {"token": TOKEN, "transport": httpx.MockTransport(server), **(client or {})}
    if flavor == "sync":
        with Diffbot(**options) as db:
            return db.research(*args, **kwargs)
    async with DiffbotAsync(**options) as db:
        return await db.research(*args, **kwargs)


# ---- request ----


@pytest.mark.anyio
@flavors
async def test_sends_one_fixed_streaming_request(flavor):
    server = Server()
    await research(flavor, server, "Who is the president of Zimbabwe?")
    (request,) = server.requests
    assert request.method == "POST"
    assert str(request.url) == "https://llm.diffbot.com/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {TOKEN}"
    assert json.loads(request.content) == {
        "model": "diffbot-search-agent",
        "messages": [{"role": "user", "content": "Who is the president of Zimbabwe?"}],
        "stream": True,
    }


@pytest.mark.anyio
@flavors
async def test_messages_are_passed_through_unchanged(flavor):
    messages = [
        {"role": "user", "content": "Who leads Japan?"},
        {"role": "assistant", "content": "..."},
        {"role": "user", "content": "  Since when?  "},
    ]
    before = [dict(message) for message in messages]
    server = Server()
    await research(flavor, server, messages=messages)
    assert json.loads(server.requests[0].content)["messages"] == before
    assert messages == before


# ---- assembling the stream ----


@pytest.mark.anyio
@flavors
@pytest.mark.parametrize(
    "body",
    [
        BODY,
        sse(ROLE, *TRACE, answered()),
        BODY + b"data: [DONE]\n\n",
        sse(ROLE, *TRACE, answered()) + b"data: [DONE]\n\n",
    ],
    ids=["stop then EOF", "EOF without stop", "stop and DONE", "DONE without stop"],
)
async def test_assembles_the_answer(flavor, body):
    result = await research(flavor, Server(content=body), "q")
    assert isinstance(result, ResearchResult)
    assert result.answer == ANSWER


@pytest.mark.anyio
@flavors
async def test_stops_reading_at_finish_reason_stop(flavor):
    stream = Stream(BODY, AssertionError("read past the stop chunk"))
    result = await research(flavor, Server(stream=stream), "q")
    assert result.answer == ANSWER
    assert stream.closed


@pytest.mark.anyio
@flavors
async def test_keeps_reasoning_apart_from_the_answer(flavor):
    result = await research(flavor, Server(), "q")
    assert result.reasoning == "Searching: president. Adding citations."
    assert "Searching" not in result.answer


@pytest.mark.anyio
@flavors
async def test_without_reasoning_or_usage(flavor):
    result = await research(flavor, Server(content=sse(answered(), STOP)), "q")
    assert result.reasoning is None
    assert result.usage is None


@pytest.mark.anyio
@flavors
async def test_returns_usage_and_every_event(flavor):
    usage = {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3}
    events = [ROLE, *TRACE, answered(), chunk({}, "stop", usage=usage)]
    result = await research(flavor, Server(content=sse(*events)), "q")
    assert result.usage == usage
    assert result.raw == events


# ---- sources ----

OBSERVED = (
    "Answer [1][2].\n\n**Sources**\n\n"
    "1. **[Mercury (planet) [NASA]](https://en.wikipedia.org/wiki/Mercury_(planet))**"
    " · en.wikipedia.org  \n"
    "   closest to the Sun\n"
    "   2. [not a source](https://example.com/note)\n"
    "2. **[Second](https://b.example/x)** · b.example\n"
)


@pytest.mark.anyio
@flavors
@pytest.mark.parametrize(
    "answer, sources",
    [
        (
            OBSERVED,
            [
                ResearchSource(
                    1,
                    "Mercury (planet) [NASA]",
                    "https://en.wikipedia.org/wiki/Mercury_(planet)",
                    "en.wikipedia.org",
                ),
                ResearchSource(2, "Second", "https://b.example/x", "b.example"),
            ],
        ),
        (
            "A [12].\r\n\r\n**Sources**\r\n\r\n12. **[T](http://a.example)**\r\n",
            [ResearchSource(12, "T", "http://a.example", None)],
        ),
        ("An answer without a source list.\n\n1. [T](https://a.example)\n", []),
        ("A.\n\n**Sources**\n\n- https://a.example\n- the other one\n", []),
        (
            "**Sources**\n\n1. [Old](https://old.example)\n\n"
            "**Sources**\n\n1. [New](https://new.example) · new.example\n",
            [ResearchSource(1, "New", "https://new.example", "new.example")],
        ),
        (
            "**Sources**\n\n"
            "1. **[A](https://a.example)** · a.example see also [B](https://b.example)\n",
            [ResearchSource(1, "A", "https://a.example", "a.example")],
        ),
    ],
    ids=[
        "observed",
        "no domain",
        "no section",
        "malformed section",
        "last heading",
        "second link on the line",
    ],
)
async def test_parses_sources_and_leaves_the_answer_alone(flavor, answer, sources):
    result = await research(flavor, Server(content=sse(answered(answer), STOP)), "q")
    assert result.sources == sources
    assert result.answer == answer


def test_parsing_a_long_malformed_source_takes_linear_time():
    answer = "**Sources**\n\n1. [" + "](http://a" * 50_000
    start = time.monotonic()
    assert parse_sources(answer) == []
    assert time.monotonic() - start < 5  # minutes if the time is quadratic


# ---- errors ----

STATUSES = [
    (400, APIError),
    (401, AuthError),
    (422, APIError),
    (429, RateLimitError),
    (500, APIError),
]
DETAILS = [
    ("messages must be a non-empty array.", "messages must be a non-empty array."),
    (
        [
            {"loc": ["body", "messages"], "msg": "Field required", "type": "missing"},
            {"loc": ["body", 0], "msg": "Input should be a string"},
            {"msg": "No location"},
        ],
        "body.messages: Field required; body.0: Input should be a string; No location",
    ),
]


@pytest.mark.anyio
@flavors
@pytest.mark.parametrize("status, error", STATUSES)
@pytest.mark.parametrize("detail, message", DETAILS, ids=["string", "array"])
async def test_errors_carry_the_detail_text(flavor, status, error, detail, message):
    with pytest.raises(APIError) as caught:
        await research(flavor, Server(status, json={"detail": detail}), "q")
    assert type(caught.value) is error
    assert caught.value.status_code == status
    assert caught.value.message == message
    assert str(caught.value) == f"Diffbot API error {status}: {message}"


@pytest.mark.parametrize("detail", [{}, {"code": 1}, [], [1], None, 7])
def test_an_unusable_detail_still_gives_a_typed_error(detail):
    body = json.dumps({"detail": detail})
    error = APIError(400, body)
    assert error.message is None
    assert str(error) == f"Diffbot API error 400: {body}"


def test_message_wins_over_detail():
    error = APIError(400, json.dumps({"message": "first", "detail": "second"}))
    assert error.message == "first"


@pytest.mark.anyio
@flavors
async def test_an_error_event_after_partial_content_raises(flavor):
    body = sse(answered("Partial"), {"detail": "Exception: Connection error."})
    with pytest.raises(APIError) as caught:
        await research(flavor, Server(content=body), "q")
    assert not isinstance(caught.value, InvalidResponseError)
    assert caught.value.message == "Exception: Connection error."


@pytest.mark.anyio
@flavors
@pytest.mark.parametrize(
    "body",
    [b"", b"data: [DONE]\n\n", sse(ROLE, *TRACE, STOP)],
    ids=["empty", "only DONE", "only reasoning"],
)
async def test_a_stream_without_an_answer_raises(flavor, body):
    with pytest.raises(InvalidResponseError):
        await research(flavor, Server(content=body), "q")


@pytest.mark.anyio
@flavors
@pytest.mark.parametrize("status", [429, 500, 503])
async def test_an_error_status_is_not_retried(flavor, status):
    server = Server(status, json={"detail": "no"})
    with pytest.raises(APIError):
        await research(flavor, server, "q", client={"retry": EAGER})
    assert len(server.requests) == 1


@pytest.mark.anyio
@flavors
async def test_a_transport_error_is_not_retried(flavor):
    server = Server(error=httpx.ReadTimeout)
    with pytest.raises(httpx.ReadTimeout):
        await research(flavor, server, "q", client={"retry": EAGER})
    assert len(server.requests) == 1


# ---- timeout ----


@pytest.mark.anyio
@flavors
@pytest.mark.parametrize(
    "client, kwargs, expected",
    [
        ({}, {}, 600),
        ({"timeout": 900}, {}, 900),
        ({"timeout": None}, {}, None),
        ({}, {"timeout": 5}, 5),
    ],
    ids=["floor", "longer client", "no limit", "explicit"],
)
async def test_timeout(flavor, client, kwargs, expected):
    server = Server()
    await research(flavor, server, "q", client=client, **kwargs)
    assert server.requests[0].extensions["timeout"]["read"] == expected


@pytest.mark.anyio
@flavors
async def test_a_zero_timeout_is_rejected(flavor):
    server = Server()
    with pytest.raises(ValidationError):
        await research(flavor, server, "q", timeout=0)
    assert server.requests == []


@pytest.mark.anyio
@flavors
async def test_a_timeout_in_the_middle_of_the_stream_reaches_the_caller(flavor):
    stream = Stream(sse(ROLE, *TRACE), httpx.ReadTimeout("stalled"))
    with pytest.raises(httpx.TimeoutException):
        await research(flavor, Server(stream=stream), "q")
    assert stream.closed


# ---- local validation ----


@pytest.mark.anyio
@flavors
@pytest.mark.parametrize(
    "kwargs",
    [
        {"query": ""},
        {"query": " \t\n"},
        {"query": 1},
        {},
        {"query": "q", "messages": [{"role": "user", "content": "q"}]},
        {"messages": []},
        {"messages": "q"},
    ],
    ids=["empty", "blank", "not a string", "neither", "both", "no messages", "not a list"],
)
async def test_invalid_input_is_rejected_before_sending(flavor, kwargs):
    server = Server()
    with pytest.raises(ValidationError):
        await research(flavor, server, **kwargs)
    assert server.requests == []


# ---- CLI ----


class StubClient:
    def research(self, question):
        return ResearchResult(
            answer=ANSWER,
            sources=[ResearchSource(1, "T", "https://a.example", "a.example")],
            reasoning="the trace",
            usage={"total_tokens": 3},
        )


def _run_cli(monkeypatch, *args):
    monkeypatch.setattr(cli, "get_client", StubClient)
    monkeypatch.setattr(cli, "is_interactive", False)
    result = CliRunner().invoke(cli.main, ["research", "q", *args])
    assert result.exit_code == 0, result.output
    return result.output


def test_cli_prints_the_answer(monkeypatch):
    assert _run_cli(monkeypatch) == ANSWER + "\n"


def test_cli_json_output(monkeypatch):
    assert json.loads(_run_cli(monkeypatch, "--json")) == {
        "answer": ANSWER,
        "sources": [
            {"index": 1, "title": "T", "url": "https://a.example", "domain": "a.example"}
        ],
        "usage": {"total_tokens": 3},
    }
