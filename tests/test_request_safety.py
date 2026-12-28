"""Plain checks of the main safety rules. Unlike ``test_laws_*.py`` they need no Hypothesis,
so they also run on Python 3.9 and 3.10."""

import httpx
import pytest

from diffbot import (
    APIError,
    Diffbot,
    DiffbotAsync,
    ExtractionError,
    InvalidResponseError,
    RetryPolicy,
    ValidationError,
    _auth,
    resolve_token,
)

TOKEN = "secret0123456789abcdef"
FAST = RetryPolicy(base_delay=0, max_delay=0)


def client(handler, **options):
    return Diffbot(TOKEN, retry=FAST, transport=httpx.MockTransport(handler), **options)


def recorder(status=200, **response):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(status, **response)

    return seen, handler


@pytest.mark.parametrize("status", [429, 500, 503])
def test_crawl_create_is_sent_once(status):
    seen, handler = recorder(status)
    with pytest.raises(APIError):
        list(client(handler).crawl("https://example.com"))
    assert len(seen) == 1


@pytest.mark.anyio
async def test_async_crawl_create_is_sent_once():
    seen, handler = recorder(503)
    db = DiffbotAsync(TOKEN, retry=FAST, transport=httpx.MockTransport(handler))
    with pytest.raises(APIError):
        async for _ in db.crawl("https://example.com"):
            pass
    assert len(seen) == 1


@pytest.mark.parametrize(
    "api",
    ["../v3/crawl?name=x&delete=1", "../v4/account", "crawl", "BULK", "", "a/b", "a\n"],
)
def test_extract_api_cannot_reach_another_endpoint(api):
    seen, handler = recorder(json={"objects": []})
    with pytest.raises(ValidationError):
        client(handler).extract("https://example.com", api=api)
    assert seen == []


def test_extraction_error_does_not_hold_the_token():
    _, handler = recorder(json={"errorCode": 500, "error": f"no access for {TOKEN}"})
    with pytest.raises(ExtractionError) as exc_info:
        client(handler).extract("https://example.com")
    assert TOKEN not in f"{exc_info.value} {exc_info.value!r} {exc_info.value.error}"


def test_a_body_that_is_not_json_is_still_a_value_error():
    _, handler = recorder(text="<html>")
    with pytest.raises(ValueError) as exc_info:
        client(handler).dql("type:Person")
    assert isinstance(exc_info.value, InvalidResponseError)
    assert exc_info.value.body == "<html>"


def test_an_unusable_credentials_file_counts_as_unset(monkeypatch, tmp_path):
    monkeypatch.delenv("DIFFBOT_API_TOKEN", raising=False)
    path = tmp_path / "credentials"
    monkeypatch.setattr(_auth, "CREDENTIALS_PATH", path)
    path.write_bytes(b"DIFFBOT_API_TOKEN=x\xff")
    assert resolve_token() == ""
    path.unlink()
    path.mkdir()
    assert resolve_token() == ""


def test_the_client_option_allows_private_urls():
    seen, handler = recorder(json={"jobs": []})
    db = client(handler, allow_private_urls=True)
    db.extract("http://10.0.0.1")
    list(db.crawl("http://10.0.0.1 localhost:3000"))
    assert seen[1].url.params["seeds"] == "http://10.0.0.1 https://localhost:3000"
    with pytest.raises(ValidationError):  # the argument wins over the client's option
        db.extract("http://10.0.0.1", allow_private_urls=False)


def test_a_failed_query_stops_a_parallel_batch():
    seen, handler = recorder(400)
    with pytest.raises(APIError):
        client(handler).dql_parallel([{"query": str(i)} for i in range(20)], workers=1)
    assert len(seen) == 1
