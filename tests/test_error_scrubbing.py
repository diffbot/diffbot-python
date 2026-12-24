import json

import httpx
import pytest

from diffbot import APIError, AuthError, Diffbot, DiffbotAsync, JobError, NotFoundError, RateLimitError

TOKEN = "secret0123456789abcdef"
ECHOED = f"https://api.diffbot.com/v3/analyze?token={TOKEN}&url=a"


def _everything(err: APIError) -> str:
    return "\n".join(
        [str(err), repr(err), repr(err.args), err.body, str(err.message), str(err.request_id), str(err.headers)]
    )


@pytest.mark.parametrize(
    "text",
    [
        "bad url /v3?token=OTHER123&x=1",
        "bad url /v3?a=1&token=OTHER123",
        "invalid token=OTHER123",
        "url%3Ftoken%3DOTHER123",
        r'{"error": "see ?token=OTHER123&url=a"}',
    ],
)
def test_token_params_scrubbed_without_knowing_the_token(text):
    err = APIError(400, text)
    assert "OTHER123" not in _everything(err)
    assert "REDACTED" in str(err)


def test_scrubbing_keeps_the_rest_of_the_message():
    err = APIError(400, f"failed: {ECHOED} and again")
    assert err.body == "failed: https://api.diffbot.com/v3/analyze?token=REDACTED&url=a and again"


def test_literal_token_scrubbed_from_all_fields():
    body = json.dumps({"message": f"token {TOKEN} rejected", "requestId": TOKEN, "request": {"token": TOKEN}})
    err = APIError(401, body, headers={"location": ECHOED, "x-echo": TOKEN}, token=TOKEN)
    assert TOKEN not in _everything(err)
    assert err.message == "token REDACTED rejected"


def test_no_partial_token_after_truncation():
    err = APIError(500, "x" * 190 + TOKEN, token=TOKEN)
    assert TOKEN[:6] not in str(err)


@pytest.mark.parametrize(
    "status,cls",
    [(400, APIError), (401, AuthError), (404, NotFoundError), (429, RateLimitError), (500, APIError)],
)
def test_client_errors_never_leak_the_token(status, cls):
    def handler(request: httpx.Request) -> httpx.Response:
        # Echo both the request URL and the bare token.
        return httpx.Response(status, text=f"{request.url} key={TOKEN}", headers={"x-url": str(request.url)})

    with Diffbot(token=TOKEN, retry=False, transport=httpx.MockTransport(handler)) as db:
        calls = [
            lambda: db.extract("example.com"),
            lambda: db.dql("type:Organization"),
            lambda: list(db.ask([{"role": "user", "content": "hi"}])),  # streamed, header auth
            lambda: db.web_search("x"),
        ]
        for call in calls:
            with pytest.raises(cls) as exc_info:
                call()
            assert exc_info.value.status_code == status
            assert TOKEN not in _everything(exc_info.value)


@pytest.mark.anyio
async def test_async_client_errors_never_leak_the_token():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"message": f"no access for {TOKEN}: {request.url}"})

    async with DiffbotAsync(token=TOKEN, transport=httpx.MockTransport(handler)) as db:
        with pytest.raises(AuthError) as exc_info:
            await db.dql("type:Organization")
    assert TOKEN not in _everything(exc_info.value)


def _crawl_create_error(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"errorCode": 500, "error": f"failed for {TOKEN}"})


def test_crawl_create_error_is_scrubbed():
    with Diffbot(token=TOKEN, transport=httpx.MockTransport(_crawl_create_error)) as db:
        with pytest.raises(APIError) as exc_info:
            list(db.crawl("https://example.com", job_name="job"))
    assert TOKEN not in _everything(exc_info.value)


@pytest.mark.anyio
async def test_async_crawl_create_error_is_scrubbed():
    async with DiffbotAsync(token=TOKEN, transport=httpx.MockTransport(_crawl_create_error)) as db:
        with pytest.raises(APIError) as exc_info:
            async for _ in db.crawl("https://example.com", job_name="job"):
                pass
    assert TOKEN not in _everything(exc_info.value)


def test_job_error_is_scrubbed():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"error": f"no job for {TOKEN}"})

    with Diffbot(token=TOKEN, transport=httpx.MockTransport(handler)) as db:
        with pytest.raises(JobError) as exc_info:
            db.crawl_download("job")
    assert TOKEN not in _everything(exc_info.value)
