import json

import httpx
import pytest

from diffbot import Diffbot, DiffbotAsync


def _handler(seen):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": []})

    return handler


@pytest.mark.parametrize("kwargs,expected", [({}, None), ({"search_archive": None}, None), ({"search_archive": False}, None), ({"search_archive": True}, "1")])
def test_search_archive_query_param(kwargs, expected):
    seen: list = []
    with Diffbot(token="test-token", transport=httpx.MockTransport(_handler(seen))) as db:
        db.dql("type:Article", **kwargs)
    assert seen[0].url.params.get("searchArchive") == expected
    assert seen[0].url.params["token"] == "test-token"
    assert json.loads(seen[0].content) == {"query": "type:Article", "size": 10}


@pytest.mark.anyio
@pytest.mark.parametrize("search_archive,expected", [(None, None), (False, None), (True, "1")])
async def test_async_search_archive_query_param(search_archive, expected):
    seen: list = []
    async with DiffbotAsync(token="test-token", transport=httpx.MockTransport(_handler(seen))) as db:
        await db.dql("type:Article", search_archive=search_archive)
    assert seen[0].url.params.get("searchArchive") == expected
    assert "search_archive" not in json.loads(seen[0].content)


def test_search_archive_through_dql_parallel():
    seen: list = []
    with Diffbot(token="test-token", transport=httpx.MockTransport(_handler(seen))) as db:
        db.dql_parallel([{"query": "type:Article", "search_archive": True}])
    assert seen[0].url.params["searchArchive"] == "1"
