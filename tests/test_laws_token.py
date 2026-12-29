"""LAW-01 to LAW-03: where the token comes from, where it goes and where it never shows."""

import json
import logging
import os
import pathlib
import tempfile
import threading
import traceback
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.parse import quote

import httpcore
import httpx
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from laws_support import CALLS, NO_WAIT, TOKEN, Recorder, flavors, outcome, run

import diffbot
from diffbot import Diffbot, DiffbotAsync, DiffbotError, ValidationError, resolve_token

ALPHANUMERIC = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
# Random, so that it occurs nowhere else in the input, with characters that need encoding.
tokens = st.builds(
    "{}{}{}".format,
    st.text(ALPHANUMERIC, min_size=16, max_size=20),
    st.text("/+=%&#:é", max_size=4),
    st.text(ALPHANUMERIC, min_size=16, max_size=20),
)


def exception_chain(exc):
    while exc is not None:
        yield exc
        exc = exc.__cause__ or exc.__context__


def printed_forms(exc):
    """Everything an error shows by default, for it and all it is chained to."""
    for link in exception_chain(exc):
        yield str(link)
        yield repr(link)
    yield "".join(traceback.format_exception(exc))


def assert_hidden(token, texts):
    for text in texts:
        assert token not in text
        assert quote(token, safe="").lower() not in text.lower()


def failures(token):
    """Every kind of failed response, each echoing the token as the server got it."""
    encoded = quote(token, safe="")
    echo = f"https://api.diffbot.com/v3/x?token={encoded} and {token}"
    headers = {"location": f"/x?token={encoded}", "x-echo": encoded}

    def lost_connection(request):
        raise httpx.ReadError(f"lost {echo}") from OSError(
            f"illegal status line {echo!r}"
        )

    def failed(status, **body):
        return lambda request: httpx.Response(status, headers=headers, **body)

    return {
        "text": lambda status: failed(status, text=echo),
        "json": lambda status: failed(
            status, json={"message": echo, "requestId": token}
        ),
        "detail": lambda status: failed(
            status, json={"detail": [{"loc": ["body", echo], "msg": echo}]}
        ),
        "reported": lambda status: failed(
            200, json={"errorCode": status, "error": echo}
        ),
        "cut short": lambda status: failed(
            200, content=json.dumps({"x": echo}).encode()[:-1]
        ),
        "transport": lambda status: lost_connection,
    }


@given(
    token=tokens,
    flavor=flavors,
    call=st.sampled_from(sorted(CALLS)),
    kind=st.sampled_from(sorted(failures("x"))),
    status=st.sampled_from([302, 400, 401, 403, 404, 429, 500, 503]),
)
@example(token=TOKEN, flavor="sync", call="extract", kind="reported", status=500)
def test_law_01_errors_never_show_the_token(token, flavor, call, kind, status):
    """For every token, call and failure, the token appears, raw or percent-encoded, in none
    of the error's str, repr and formatted traceback, including chained causes, even when
    the server or the HTTP library echoes it.

    Authority: LAW-01, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-01;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: raw return values, frame locals and an error's request object are not output.
    """
    handler = failures(token)[kind](status)
    result = outcome(run, flavor, handler, CALLS[call][0], token=token)
    if isinstance(result, Exception):
        assert_hidden(token, printed_forms(result))
    else:  # only undecoded passthrough can accept a body that is cut short
        assert kind == "cut short"


class _Records(logging.Handler):
    def __init__(self):
        super().__init__(logging.DEBUG)
        self.messages = []

    def emit(self, record):
        self.messages.append(self.format(record))


@contextmanager
def captured_logs():
    """Every record from the HTTP libraries and the SDK, at DEBUG and above."""
    root, records = logging.getLogger(), _Records()
    level = root.level
    root.addHandler(records)
    root.setLevel(logging.DEBUG)
    try:
        yield records.messages
    finally:
        root.setLevel(level)
        root.removeHandler(records)


@given(token=tokens, flavor=flavors, status=st.sampled_from([200, 302, 401, 500]))
def test_law_01_logs_never_show_the_token(token, flavor, status):
    """For every token and outcome, the token appears, raw or percent-encoded, in no log
    record at DEBUG or above, from the SDK or its HTTP libraries, even when the server
    echoes it.

    Authority: LAW-01, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-01;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: covers diffbot.com hosts only; logs for other base URLs are left alone.
    """
    encoded = quote(token, safe="")
    # The real connection code runs, on a network that replays these bytes.
    replay = [
        f"HTTP/1.1 {status} Echo\r\nLocation: /x?token={encoded}\r\nX-Echo: {token}\r\n"
        f"Content-Length: 2\r\n\r\n{{}}".encode()
    ]
    if flavor == "sync":
        transport = httpx.HTTPTransport()
        transport._pool = httpcore.ConnectionPool(
            network_backend=httpcore.MockBackend(replay)
        )
    else:
        transport = httpx.AsyncHTTPTransport()
        transport._pool = httpcore.AsyncConnectionPool(
            network_backend=httpcore.AsyncMockBackend(replay)
        )
    with captured_logs() as messages:
        outcome(
            run,
            flavor,
            None,
            CALLS["extract"][0],
            token=token,
            retry=False,
            transport=transport,
        )
    assert any(
        message.startswith("HTTP Request: GET https://api.diffbot.com/v3/analyze")
        for message in messages
    )
    assert any("receive_response_headers.complete" in message for message in messages)
    assert_hidden(token, messages)


@given(token=tokens)
def test_law_01_client_debug_forms_never_show_the_token(token):
    """For every token, the default str and repr of a client do not contain it.

    Authority: LAW-01, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-01;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: reading ``client.token`` is not output.
    """
    for client in (Diffbot(token), DiffbotAsync(token)):
        assert_hidden(token, [str(client), repr(client)])


class _Origin:
    """A local HTTP server that records what it receives. ``redirect`` sends it elsewhere."""

    def __init__(self):
        origin = self
        self.received = []
        self.redirect = None

        class Handler(BaseHTTPRequestHandler):
            def answer(self):
                self.rfile.read(int(self.headers.get("content-length") or 0))
                origin.received.append(f"{self.requestline}\n{self.headers}")
                status, location = origin.redirect or (200, None)
                self.send_response(status)
                if location:
                    self.send_header("Location", location)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"[]")

            do_GET = do_POST = answer

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture(scope="module")
def origins():
    pair = _Origin(), _Origin()
    yield pair
    for origin in pair:
        origin.close()


@given(
    flavor=flavors,
    call=st.sampled_from(sorted(CALLS)),
    status=st.sampled_from([301, 302, 303, 307, 308]),
)
@example(flavor="sync", call="crawl_download", status=302)
@example(flavor="async", call="crawl_download", status=307)
def test_law_02_a_redirect_never_takes_the_token_elsewhere(
    origins, flavor, call, status
):
    """For every call and every redirect to another origin, the token is attached only to
    requests for the configured base URLs.

    Authority: LAW-02, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-02;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: a redirect target that already contains the token because the server put it
    there is not covered.
    """
    configured, other = origins
    configured.received, other.received = [], []
    configured.redirect = status, f"{other.url}/elsewhere"
    bases = dict.fromkeys(
        ("api_base", "kg_base", "llm_base", "nlp_base"), configured.url
    )
    outcome(run, flavor, None, CALLS[call][0], transport=None, **bases)
    assert configured.received
    if call != "ontology":  # public: it is fetched without a token
        assert all(TOKEN in request for request in configured.received)
    assert not any(TOKEN in request for request in other.received)


@given(call=st.sampled_from(sorted(CALLS)), flavor=flavors)
def test_law_02_the_default_destination_is_https_on_diffbot_com(call, flavor):
    """For every call, without a configured base URL, requests go to https on diffbot.com or
    one of its subdomains.

    Authority: LAW-02, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-02;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover base URLs set by a developer.
    """
    server = Recorder(CALLS[call][1])
    run(flavor, server, CALLS[call][0])
    assert server.requests
    for request in server.requests:
        assert request.url.scheme == "https"
        assert request.url.host.endswith(".diffbot.com")


# None: the source is absent. Values are distinct, so the result shows which one was used.
def _source(name):
    return st.sampled_from([None, "", " \t\r\n", f"{name}-token", f"  {name}-token\n"])


FILES = {
    "missing": None,
    "a directory": None,
    "invalid UTF-8": b"DIFFBOT_API_TOKEN=file-secret\xff\xfe\n",
    "no matching line": b"OTHER=file-secret\n",
    "blank": b"DIFFBOT_API_TOKEN=  \n",
    "set": b"# comment\nDIFFBOT_API_TOKEN= file-token \n",
}
if hasattr(os, "geteuid") and os.geteuid() != 0:  # root can read everything
    FILES["no permission"] = b"DIFFBOT_API_TOKEN=file-secret\n"


@contextmanager
def token_sources(environment, file):
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder) / "credentials"
        if file == "a directory":
            path.mkdir()
        elif FILES[file] is not None:
            path.write_bytes(FILES[file])
            path.chmod(0 if file == "no permission" else 0o600)
        with (
            mock.patch.object(diffbot._auth, "CREDENTIALS_PATH", path),
            mock.patch.dict(os.environ),
        ):
            os.environ.pop("DIFFBOT_API_TOKEN", None)
            if environment is not None:
                os.environ["DIFFBOT_API_TOKEN"] = environment
            yield


@given(
    argument=_source("argument"),
    environment=_source("environment"),
    file=st.sampled_from(sorted(FILES)),
    flavor=flavors,
)
@example(argument=None, environment=None, file="invalid UTF-8", flavor="sync")
@example(argument=None, environment=None, file="a directory", flavor="sync")
def test_law_03_the_first_token_that_is_not_blank_is_used(
    argument, environment, file, flavor
):
    """For every combination of sources, the token used is the first non-blank value of the
    argument, ``DIFFBOT_API_TOKEN`` and the credentials file, trimmed. An unusable file
    counts as unset. If every source is unset, the call is rejected and nothing is sent.

    Authority: LAW-03, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-03;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover quoted values in the file or Unicode whitespace.
    """
    in_file = "file-token" if file == "set" else None
    usable = [
        source.strip()
        for source in (argument, environment, in_file)
        if source and source.strip()
    ]
    server = Recorder(b'{"objects": []}')

    def extract():
        return run(flavor, server, CALLS["extract"][0], token=resolve_token(argument))

    with token_sources(environment, file):
        if usable:
            extract()
            assert [
                request.url.params["token"] for request in server.requests
            ] == usable[:1]
        else:
            with pytest.raises(ValidationError) as caught:
                extract()
            assert server.requests == []
            assert not any(
                "file-secret" in text for text in printed_forms(caught.value)
            )


@given(
    before=st.text(ALPHANUMERIC, min_size=8),
    control=st.sampled_from([chr(code) for code in (*range(0x20), *range(0x7F, 0xA0))]),
    after=st.text(ALPHANUMERIC, min_size=8),
    client=st.sampled_from([Diffbot, DiffbotAsync]),
)
def test_law_03_a_token_with_a_control_character_is_rejected(
    before, control, after, client
):
    """For every token that contains a control character, the client is rejected locally with
    a validation error that does not echo the token.

    Authority: LAW-03, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-03;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: outer whitespace is trimmed first, so it is not covered here.
    """
    with pytest.raises(ValidationError) as caught:
        client(f"{before}{control}{after}")
    assert not any(
        before in text or after in text for text in printed_forms(caught.value)
    )


@given(blank=st.text(" \t\r\n\v\f"), client=st.sampled_from([Diffbot, DiffbotAsync]))
def test_law_03_a_blank_token_is_rejected(blank, client):
    """For every token that is empty or only whitespace, the client is rejected locally.

    Authority: LAW-03, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-03;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover Unicode whitespace.
    """
    with pytest.raises(DiffbotError) as caught:
        client(blank, retry=NO_WAIT)
    assert isinstance(caught.value, ValidationError)
