import asyncio
import logging

import httpx
import pytest

from diffbot import Diffbot, DiffbotAsync
from diffbot._logging import _TokenRedactingFilter

TOKEN = "secret_test_token"
URL = f"https://api.diffbot.com/v3/analyze?token={TOKEN}&url=a"
REDACTED_URL = "https://api.diffbot.com/v3/analyze?token=REDACTED&url=a"


def ok(request: httpx.Request) -> httpx.Response:
    assert request.url.params["token"] == TOKEN  # the request itself is not altered
    return httpx.Response(200, json={"objects": []})


def httpx_messages(caplog) -> str:
    return "\n".join(r.getMessage() for r in caplog.records if r.name == "httpx")


def redact(msg, *args) -> logging.LogRecord:
    record = logging.LogRecord("httpx", logging.INFO, __file__, 1, msg, args, None)
    assert _TokenRedactingFilter().filter(record) is True
    return record


@pytest.mark.parametrize("level", [logging.INFO, logging.DEBUG])
def test_httpx_request_log_redacts_token(caplog, level):
    caplog.set_level(level, logger="httpx")
    with Diffbot(token=TOKEN, transport=httpx.MockTransport(ok)) as db:
        db.extract("https://example.com")
    logs = httpx_messages(caplog)
    assert "HTTP Request: GET https://api.diffbot.com/v3/analyze?" in logs
    assert "token=REDACTED" in logs
    assert TOKEN not in logs
    assert TOKEN not in caplog.text
    assert logging.getLogger("httpx").level == level


async def _extract_async():
    async with DiffbotAsync(token=TOKEN, transport=httpx.MockTransport(ok)) as db:
        await db.extract("https://example.com")


def test_async_httpx_request_log_redacts_token(caplog):
    caplog.set_level(logging.INFO, logger="httpx")
    asyncio.run(_extract_async())
    logs = httpx_messages(caplog)
    assert "token=REDACTED" in logs
    assert TOKEN not in logs


def test_filter_is_attached_once():
    Diffbot(token="a")
    Diffbot(token="b")
    DiffbotAsync(token="c")
    filters = logging.getLogger("httpx").filters
    assert sum(isinstance(f, _TokenRedactingFilter) for f in filters) == 1


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/x?token=abc",
        "https://notdiffbot.com/x?token=abc",
        "https://diffbot.com.example.com/x?token=abc",
        "https://api.diffbot.com/v3/analyze?url=a",
    ],
)
def test_other_hosts_and_tokenless_urls_are_untouched(caplog, url):
    Diffbot(token="t")
    caplog.set_level(logging.INFO, logger="httpx")
    httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200))).get(url)
    assert f"HTTP Request: GET {url}" in httpx_messages(caplog)


def test_redacts_url_and_string_args_in_place():
    record = redact("%s %s %d", httpx.URL(URL), URL, 200)
    assert record.args == (httpx.URL(REDACTED_URL), REDACTED_URL, 200)
    assert record.getMessage() == f"{REDACTED_URL} {REDACTED_URL} 200"


def test_redacts_dict_args():
    record = redact("%(method)s %(url)s", {"method": "GET", "url": httpx.URL(URL)})
    assert record.getMessage() == f"GET {REDACTED_URL}"


def test_redacts_string_msg():
    assert redact(f"GET {URL}").getMessage() == f"GET {REDACTED_URL}"


@pytest.mark.parametrize(
    "msg, arg",
    [
        ("https://api.diffbot.com/v3/analyze?token=%s", TOKEN),
        ("%r", httpx.Request("GET", URL)),
        ("%s", [URL]),
    ],
)
def test_redacts_when_piecewise_redaction_is_not_enough(msg, arg):
    message = redact(msg, arg).getMessage()
    assert "token=REDACTED" in message
    assert TOKEN not in message
