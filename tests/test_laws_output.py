"""LAW-09 and LAW-10: errors have a size limit, and results are decoded without loss."""

import json

import httpx
from hypothesis import example, given
from hypothesis import strategies as st
from laws_support import (
    QUESTION,
    READS,
    ByteStream,
    delta,
    flavors,
    json_values,
    outcome,
    run,
    split_bytes,
    sse,
)

from diffbot import DiffbotError

ERROR_CAP = 1000  # documented on DiffbotError
MARKER = "[truncated]"
# Around the cap, with characters that grow when they are escaped.
sizes = (
    st.integers(0, 300) | st.integers(ERROR_CAP - 150, ERROR_CAP + 50) | st.just(50_000)
)
fillers = st.sampled_from(["x", '"', "\n", "\\", "é", "😀", "<"])


@given(
    flavor=flavors,
    call=st.sampled_from(sorted(READS)),
    status=st.sampled_from([200, 400, 401, 404, 429, 500]),
    shape=st.sampled_from(["message", "error", "text"]),
    filler=fillers,
    size=sizes,
)
@example(
    flavor="sync", call="extract", status=500, shape="message", filler="x", size=50_000
)
@example(
    flavor="sync", call="extract", status=200, shape="error", filler="x", size=50_000
)
def test_law_09_error_messages_are_capped(flavor, call, status, shape, filler, size):
    """For every error, its message is within the documented cap, including text copied from
    the response. If anything was cut the message says so, and if nothing was it does not.
    The error's ``body`` keeps the full text.

    Authority: LAW-09, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-09;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: SDK return values are never capped. Length is counted in code points.
    """
    text = f"start {filler * size} end"
    body = text if shape == "text" else json.dumps({"errorCode": 500, shape: text})
    error = outcome(
        run, flavor, lambda request: httpx.Response(status, text=body), READS[call][0]
    )
    if not isinstance(error, DiffbotError):
        assert (
            status == 200 and shape == "text"
        )  # a CSV or raw body is returned as it is
        return
    if status == 200 and shape == "text" and call in ("ask", "ask_json", "research", "dql_jsonl"):
        text = text.partition("\n")[0].strip()  # read line by line: this one failed
    message = str(error)
    assert len(message) <= ERROR_CAP
    assert (MARKER in message) == (text not in message)
    if hasattr(error, "body"):
        assert text in error.body or text in json.loads(error.body).values()


def chunked(data, draw_from):
    return lambda request: httpx.Response(
        200, stream=ByteStream(draw_from(split_bytes(data)))
    )


@given(
    data=st.data(),
    flavor=flavors,
    value=json_values,
    call=st.sampled_from(["extract", "dql", "web_search", "account"]),
    ascii_only=st.booleans(),
)
def test_law_10_json_is_decoded_without_loss(data, flavor, value, call, ascii_only):
    """For every successful JSON response, however it is split into chunks, the SDK returns
    the same value as an independent parser would.

    Authority: LAW-10, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-10;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover duplicate object keys.
    """
    payload = {"value": value}
    handler = chunked(json.dumps(payload, ensure_ascii=ascii_only).encode(), data.draw)
    assert run(flavor, handler, READS[call][0]) == payload


@given(
    data=st.data(),
    flavor=flavors,
    records=st.lists(json_values.map(lambda value: {"value": value}), max_size=5),
    line_end=st.sampled_from(["\n", "\r\n", "\n\n"]),
    last_line_end=st.booleans(),
)
@example(
    data=None,
    flavor="sync",
    records=[{"value": "a\u2028b\x85c\x1cd"}],
    line_end="\n",
    last_line_end=True,
)
def test_law_10_json_lines_are_decoded_without_loss(
    data, flavor, records, line_end, last_line_end
):
    """For every JSON Lines response, the SDK returns the same records in the same order.
    Records end only at a line break, never at a character inside a value.

    Authority: LAW-10, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-10;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover duplicate object keys.
    """
    text = line_end.join(json.dumps(record, ensure_ascii=False) for record in records)
    text += line_end if last_line_end else ""
    handler = chunked(text.encode(), data.draw if data else lambda _: [text.encode()])
    assert run(flavor, handler, lambda db: db.dql("q", format="jsonl")) == records


@given(data=st.data(), flavor=flavors, text=st.text(), content=st.binary())
def test_law_10_other_formats_are_passed_through(data, flavor, text, content):
    """For every CSV and spreadsheet response, the SDK returns the text or bytes that were
    sent, without changes.

    Authority: LAW-10, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-10;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover a text response in an encoding other than UTF-8.
    """
    csv_handler, binary_handler = (
        chunked(text.encode(), data.draw),
        chunked(content, data.draw),
    )
    assert run(flavor, csv_handler, lambda db: db.dql("q", format="csv")) == text
    assert (
        run(flavor, csv_handler, lambda db: db.crawl_download("job", format="csv"))
        == text
    )
    assert run(flavor, binary_handler, lambda db: db.dql("q", format="xlsx")) == content
    assert run(flavor, binary_handler, lambda db: db.dql("q", raw=True)) == content


answers = st.lists(
    st.text(min_size=1)
    | st.sampled_from(
        ["data: ", "\n\ndata: [DONE]", "a\u2028b", "\x85", "\r", "[DONE]"]
    ),
    min_size=1,
    max_size=6,
)


@given(
    data=st.data(),
    flavor=flavors,
    deltas=answers,
    ascii_only=st.booleans(),
    ending=st.sampled_from([b"", b"data: [DONE]\n\n", b": keep-alive\n\n"]),
)
@example(
    data=None,
    flavor="sync",
    deltas=["the data: field", "a\u2028b\x85c"],
    ascii_only=False,
    ending=b"",
)
def test_law_10_the_answer_is_every_delta_joined(
    data, flavor, deltas, ascii_only, ending
):
    """For every ``ask`` stream, however it is split into chunks, the pieces joined together
    equal all the text deltas joined together.

    Authority: LAW-10, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-10;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover empty deltas, or framing other than ``data: `` and one JSON value.
    """
    lines = [
        f"data: {json.dumps(delta(text), ensure_ascii=ascii_only)}\n\n".encode()
        for text in deltas
    ]
    body = b"".join(lines) + ending
    handler = chunked(body, data.draw if data else lambda _: [body])
    assert "".join(run(flavor, handler, lambda db: db.ask(QUESTION))) == "".join(deltas)


@given(flavor=flavors, value=json_values.filter(lambda value: value is not None))
@example(flavor="sync", value={"html": "<think>kept</think> ```"})
def test_law_10_a_json_answer_is_not_rewritten(flavor, value):
    """For every answer that is valid JSON, ``ask_json`` returns the same value as an
    independent parser would.

    Authority: LAW-10, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-10;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover answers wrapped in other text.
    """
    body = sse(delta(json.dumps(value)))
    assert (
        run(
            flavor,
            lambda request: httpx.Response(200, content=body),
            lambda db: db.ask_json(QUESTION),
        )
        == value
    )


@given(
    data=st.data(),
    flavor=flavors,
    deltas=answers,
    trace=st.lists(st.text(min_size=1), max_size=4),
    ascii_only=st.booleans(),
)
def test_law_10_research_joins_every_delta(data, flavor, deltas, trace, ascii_only):
    """For every ``research`` stream, however it is split into chunks, ``answer`` equals all
    the text deltas joined together, and ``reasoning`` all the reasoning deltas.

    Authority: LAW-10, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-10;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover empty deltas, or framing other than ``data: `` and one JSON value.
    """
    events = [
        {"choices": [{"delta": {"content": None, "reasoning_content": text}}]}
        for text in trace
    ] + [delta(text) for text in deltas]
    body = b"".join(
        f"data: {json.dumps(event, ensure_ascii=ascii_only)}\n\n".encode()
        for event in events
    )
    result = run(flavor, chunked(body, data.draw), lambda db: db.research("q"))
    assert result.answer == "".join(deltas)
    assert result.reasoning == ("".join(trace) or None)
