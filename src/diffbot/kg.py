"""Diffbot Knowledge Graph APIs: DQL search and the ontology."""

import asyncio
import pathlib
import threading
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from typing import TYPE_CHECKING, Any, Dict, List, Mapping, Optional, Sequence

from ._constants import KG_BASE
from ._decode import as_async, json_lines, json_object, passthrough
from ._numbers import check_finite, check_integer
from .errors import ValidationError
from .ontology import Ontology
from .types import DqlCluster, DqlJsonMode, DqlType, ExportFormat

if TYPE_CHECKING:
    from .client import Diffbot, DiffbotAsync

KG_DQL_ENDPOINT = f"{KG_BASE}/kg/v3/dql"
KG_ONTOLOGY_ENDPOINT = f"{KG_BASE}/kg/ontology"

#: Parameters with their own ``dql()`` option (or set by the SDK), which ``extra`` may not name.
_RESERVED_WIRE = frozenset(
    {
        "token",
        "query",
        "size",
        "from",
        "format",
        "filter",
        "exportspec",
        "type",
        "col",
        "filterExclude",
        "exportseparator",
        "exportfile",
        "jsonmode",
        "nonCanonicalFacts",
        "noDedupArticles",
        "cluster",
        "searchArchive",
    }
)
_RESERVED_WIRE_LOWER = frozenset(name.lower() for name in _RESERVED_WIRE)


def _build_dql_body(
    query: str,
    size: int,
    from_: int,
    format: ExportFormat,
    filter: Optional[str],
    exportspec: Optional[str],
    extra: Optional[Mapping[str, Any]],
    named: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """JSON body for ``POST /kg/v3/dql`` (``DqlPostRequest``). The token is *not* part
    of the body; it travels in the query string, as the spec's security scheme says."""
    body: Dict[str, Any] = {"query": query, "size": check_integer("size", size, minimum=0, special=-1)}
    from_ = check_integer("from_", from_, minimum=0)
    if from_:
        body["from"] = from_
    if format != "json":
        body["format"] = format
    if filter is not None:
        body["filter"] = filter
    if exportspec is not None:
        body["exportspec"] = exportspec
    if named:
        # ``named`` maps wire names to values; ``None`` means "not set".
        body.update({k: v for k, v in named.items() if v is not None})
    if extra:
        clash = sorted(str(name) for name in extra if str(name).lower() in _RESERVED_WIRE_LOWER)
        if clash:
            raise ValidationError(
                f"extra may not set {', '.join(clash)}: use the named dql() argument instead (token is set by the SDK)"
            )
        check_finite("extra", extra)
        body.update(extra)
    return body


def _named_dql_options(
    type: Optional[DqlType],
    col: Optional[str],
    filter_exclude: Optional[str],
    exportseparator: Optional[str],
    exportfile: Optional[str],
    jsonmode: Optional[DqlJsonMode],
    non_canonical_facts: Optional[bool],
    no_dedup_articles: Optional[bool],
    cluster: Optional[DqlCluster],
) -> Dict[str, Any]:
    """Python names -> wire names for the named DQL options."""
    return {
        "type": type,
        "col": col,
        "filterExclude": filter_exclude,
        "exportseparator": exportseparator,
        "exportfile": exportfile,
        "jsonmode": jsonmode,
        "nonCanonicalFacts": non_canonical_facts,
        "noDedupArticles": no_dedup_articles,
        "cluster": cluster,
    }


def _dql_params(client: Any, search_archive: Optional[bool]) -> Dict[str, Any]:
    """Query string for ``POST /kg/v3/dql``."""
    params: Dict[str, Any] = {"token": client.token}
    if search_archive:
        params["searchArchive"] = 1
    return params


def _decode_dql(response: Any, format: ExportFormat, raw: bool, token: str) -> Any:
    """Decode a DQL response by ``format``: json -> dict, csv -> str, xls/xlsx -> bytes,
    jsonl -> iterator of entities. ``raw=True`` always returns the undecoded bytes."""
    if raw or format in ("xls", "xlsx"):
        return passthrough(response, token).content
    if format == "csv":
        return passthrough(response, token).text
    if format == "jsonl":
        return json_lines(response, token)
    return json_object(response, token)


# The public, overloaded signatures live on ``Diffbot.dql`` / ``DiffbotAsync.dql``;
# these module-level implementations return ``Any`` and are shared by both.
def dql(
    client: "Diffbot",
    query: str,
    *,
    size: int = 10,
    from_: int = 0,
    format: ExportFormat = "json",
    filter: Optional[str] = None,
    exportspec: Optional[str] = None,
    extra: Optional[Mapping[str, Any]] = None,
    raw: bool = False,
    type: Optional[DqlType] = None,
    col: Optional[str] = None,
    filter_exclude: Optional[str] = None,
    exportseparator: Optional[str] = None,
    exportfile: Optional[str] = None,
    jsonmode: Optional[DqlJsonMode] = None,
    non_canonical_facts: Optional[bool] = None,
    no_dedup_articles: Optional[bool] = None,
    cluster: Optional[DqlCluster] = None,
    search_archive: Optional[bool] = None,
) -> Any:
    named = _named_dql_options(
        type, col, filter_exclude, exportseparator, exportfile, jsonmode,
        non_canonical_facts, no_dedup_articles, cluster,
    )
    body = _build_dql_body(query, size, from_, format, filter, exportspec, extra, named)
    response = client.request("POST", client.dql_url, params=_dql_params(client, search_archive), json=body)
    return _decode_dql(response, format, raw, client.token)


async def dql_async(
    client: "DiffbotAsync",
    query: str,
    *,
    size: int = 10,
    from_: int = 0,
    format: ExportFormat = "json",
    filter: Optional[str] = None,
    exportspec: Optional[str] = None,
    extra: Optional[Mapping[str, Any]] = None,
    raw: bool = False,
    type: Optional[DqlType] = None,
    col: Optional[str] = None,
    filter_exclude: Optional[str] = None,
    exportseparator: Optional[str] = None,
    exportfile: Optional[str] = None,
    jsonmode: Optional[DqlJsonMode] = None,
    non_canonical_facts: Optional[bool] = None,
    no_dedup_articles: Optional[bool] = None,
    cluster: Optional[DqlCluster] = None,
    search_archive: Optional[bool] = None,
) -> Any:
    named = _named_dql_options(
        type, col, filter_exclude, exportseparator, exportfile, jsonmode,
        non_canonical_facts, no_dedup_articles, cluster,
    )
    body = _build_dql_body(query, size, from_, format, filter, exportspec, extra, named)
    response = await client.request("POST", client.dql_url, params=_dql_params(client, search_archive), json=body)
    decoded = _decode_dql(response, format, raw, client.token)
    return as_async(decoded) if format == "jsonl" and not raw else decoded


def dql_parallel(
    client: "Diffbot",
    queries: Sequence[Dict[str, Any]],
    *,
    workers: int = 8,
) -> List[Any]:
    workers = check_integer("workers", workers, minimum=1)
    if not queries:
        return []
    stop = threading.Event()

    def _one(query: Dict[str, Any]) -> Any:
        if stop.is_set():
            return None  # never seen: the failure that set ``stop`` is raised below
        try:
            return dql(client, **query)
        except BaseException:
            stop.set()
            raise

    executor = ThreadPoolExecutor(max_workers=min(workers, len(queries)))
    try:
        futures = [executor.submit(_one, query) for query in queries]
        wait(futures, return_when=FIRST_EXCEPTION)
    finally:
        # After a failure or an interrupt, drop the queries that haven't started, and wait
        # for the running ones so that nothing is sent after this call returns.
        stop.set()
        executor.shutdown(wait=True, cancel_futures=True)
    # Raises the first failure in input order; queries are only cancelled after a failure.
    return [future.result() for future in futures if not future.cancelled()]


async def dql_parallel_async(
    client: "DiffbotAsync",
    queries: Sequence[Dict[str, Any]],
    *,
    workers: int = 8,
) -> List[Any]:
    workers = check_integer("workers", workers, minimum=1)
    if not queries:
        return []
    sem = asyncio.Semaphore(workers)
    stop = asyncio.Event()

    async def _one(q: Dict[str, Any]) -> Any:
        async with sem:
            # A failure frees its slot before the rest is cancelled below, so check here too.
            if stop.is_set():
                return None
            try:
                return await dql_async(client, **q)
            except BaseException:
                stop.set()
                raise

    tasks = [asyncio.ensure_future(_one(q)) for q in queries]
    try:
        return list(await asyncio.gather(*tasks))
    except BaseException:
        # Stop the rest of the batch, and wait until it has stopped, before raising.
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        raise


def _check_ontology(response: Any, token: str) -> Any:
    """Return ``response`` if it holds a JSON object, so an error page is never cached."""
    json_object(response, token)
    return response


def dql_fetch_ontology_text(client: "Diffbot") -> str:
    """Download the ontology and return the raw JSON text, undecoded."""
    return _check_ontology(client.request("GET", client.ontology_url), client.token).text


async def dql_fetch_ontology_text_async(client: "DiffbotAsync") -> str:
    """Async variant of :func:`dql_fetch_ontology_text`."""
    return _check_ontology(await client.request("GET", client.ontology_url), client.token).text


def _write_ontology(dest: pathlib.Path, content: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(content)


def dql_refresh_ontology(client: "Diffbot", dest: pathlib.Path) -> None:
    response = _check_ontology(client.request("GET", client.ontology_url), client.token)
    _write_ontology(dest, response.content)


async def dql_refresh_ontology_async(client: "DiffbotAsync", dest: pathlib.Path) -> None:
    """Async variant of :func:`dql_refresh_ontology`."""
    response = _check_ontology(await client.request("GET", client.ontology_url), client.token)
    writing = asyncio.ensure_future(asyncio.to_thread(_write_ontology, dest, response.content))
    try:
        await asyncio.shield(writing)
    except asyncio.CancelledError:
        await asyncio.wait([writing])  # a thread can't be cancelled; don't leave it running
        raise


def dql_fetch_ontology(client: "Diffbot") -> Ontology:
    """Download the ontology and return it as a queryable :class:`Ontology`.

    Performs no caching — the caller decides whether and where to hold onto the
    result. Use :func:`dql_refresh_ontology` instead to persist raw bytes to disk,
    or :func:`dql_fetch_ontology_text` for the raw JSON text.
    """
    return Ontology(json_object(client.request("GET", client.ontology_url), client.token))


async def dql_fetch_ontology_async(client: "DiffbotAsync") -> Ontology:
    """Async variant of :func:`dql_fetch_ontology`."""
    return Ontology(json_object(await client.request("GET", client.ontology_url), client.token))
