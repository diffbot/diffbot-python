"""The Diffbot client classes (sync and async)."""

import pathlib
from types import TracebackType
from typing import TYPE_CHECKING, Any, AsyncIterator, Dict, Iterator, List, Literal, Mapping, Optional, Sequence, Type, Union, overload

import httpx

from . import __version__
from ._constants import API_BASE, DEFAULT_TIMEOUT, KG_BASE, LLM_BASE, NLP_HOST_BASE
from ._auth import require_token
from ._logging import install_httpx_token_filter
from ._numbers import check_timeout
from ._transport import (
    QueryParams,
    RetryPolicy,
    no_cookies,
    request as _transport_request,
    request_async as _transport_request_async,
    resolve_retry_policy,
)
from .types import (
    AccountResponse,
    AnalyzeExtractOptions,
    ArticleExtractOptions,
    ArticleExtractResponse,
    ChatMessage,
    CrawlDataRecord,
    CrawlDownloadFormat,
    CrawlJob,
    CustomExtractOptions,
    DiscussionExtractOptions,
    DqlCluster,
    DqlJsonMode,
    DqlOptions,
    DqlType,
    DiscussionExtractResponse,
    DqlEntity,
    DqlResponse,
    EntitiesResponse,
    EventExtractOptions,
    EventExtractResponse,
    ExportFormat,
    ExtractResponse,
    ImageExtractOptions,
    ImageExtractResponse,
    JobExtractOptions,
    JobExtractResponse,
    ListExtractOptions,
    ListExtractResponse,
    NlpCustomSummary,
    NlpField,
    NlpFormat,
    NlpResponse,
    ProductExtractOptions,
    ProductExtractResponse,
    ResearchResult,
    ResponseFormat,
    SnippetLength,
    VideoExtractOptions,
    VideoExtractResponse,
    WebSearchResponse,
)
from .account import (
    account as _account,
    account_async as _account_async,
    verify_token as _verify_token,
    verify_token_async as _verify_token_async,
)
from .extract import extract as _extract, extract_async as _extract_async
from .ask import (
    ask as _ask,
    ask_async as _ask_async,
    ask_json as _ask_json,
    ask_json_async as _ask_json_async,
)
from .research import research as _research, research_async as _research_async
from .crawl import (
    CrawlEvent,
    crawl as _crawl,
    crawl_async as _crawl_async,
    crawl_delete_job as _crawl_delete_job,
    crawl_delete_job_async as _crawl_delete_job_async,
    crawl_download as _crawl_download,
    crawl_download_async as _crawl_download_async,
    crawl_get_job as _crawl_get_job,
    crawl_get_job_async as _crawl_get_job_async,
    crawl_list_jobs as _crawl_list_jobs,
    crawl_list_jobs_async as _crawl_list_jobs_async,
)
from .kg import (
    dql as _dql,
    dql_async as _dql_async,
    dql_fetch_ontology as _dql_fetch_ontology,
    dql_fetch_ontology_async as _dql_fetch_ontology_async,
    dql_fetch_ontology_text as _dql_fetch_ontology_text,
    dql_fetch_ontology_text_async as _dql_fetch_ontology_text_async,
    dql_parallel as _dql_parallel,
    dql_parallel_async as _dql_parallel_async,
    dql_refresh_ontology as _dql_refresh_ontology,
    dql_refresh_ontology_async as _dql_refresh_ontology_async,
)
from .ontology import Ontology
from .web_search import (
    web_search as _web_search,
    web_search_async as _web_search_async,
)
from .nlp import (
    entities as _entities,
    entities_async as _entities_async,
    nlp as _nlp,
    nlp_async as _nlp_async,
)


if TYPE_CHECKING:
    # Only the type checker needs this (``**options: Unpack[...]`` in the overloads below).
    from typing_extensions import Unpack


class Diffbot:
    """Client for the Diffbot APIs.

    Example:
        >>> from diffbot import Diffbot, resolve_token
        >>> db = Diffbot(token=resolve_token())  # env var or ~/.diffbot/credentials
        >>> db.extract("https://example.com")
    """

    def __init__(
        self,
        token: str,
        *,
        timeout: Optional[float] = DEFAULT_TIMEOUT,
        retry: Union[RetryPolicy, bool, None] = None,
        api_base: str = API_BASE,
        kg_base: str = KG_BASE,
        llm_base: str = LLM_BASE,
        nlp_base: str = NLP_HOST_BASE,
        analyze_url: Optional[str] = None,
        llm_url: Optional[str] = None,
        search_agent_url: Optional[str] = None,
        crawler_url: Optional[str] = None,
        web_search_url: Optional[str] = None,
        nlp_url: Optional[str] = None,
        dql_url: Optional[str] = None,
        ontology_url: Optional[str] = None,
        transport: Optional[httpx.BaseTransport] = None,
        allow_private_urls: bool = False,
    ):
        """``token`` is trimmed; a blank one raises ``ValidationError``, as does a
        ``timeout`` that is not a positive number of seconds (``None`` means no limit).

        ``allow_private_urls=True`` lets ``extract`` and ``crawl`` accept URLs on private,
        local and reserved hosts, e.g. for a private Diffbot deployment.
        """
        self.token = require_token(token)
        self.allow_private_urls = allow_private_urls
        self.api_base = api_base
        self.kg_base = kg_base
        self.llm_base = llm_base
        self.nlp_base = nlp_base
        # analyze_url/crawler_url are bases the SDK appends to (/{api}, /data); the
        # rest are complete endpoints. Each *_url option wins over its matching base
        # when set, so pointing the whole SDK at a staging host is a one-liner while
        # still allowing a single endpoint to be overridden independently.
        self.analyze_url = analyze_url or f"{api_base}/v3"
        self.crawler_url = crawler_url or f"{api_base}/v3/crawl"
        self.account_url = f"{api_base}/v4/account"
        self.llm_url = llm_url or f"{llm_base}/rag/v1/chat/completions"
        self.search_agent_url = search_agent_url or f"{llm_base}/v1/chat/completions"
        self.web_search_url = web_search_url or f"{llm_base}/api/v1/web_search"
        self.nlp_url = nlp_url or f"{nlp_base}/v1/"
        self.dql_url = dql_url or f"{kg_base}/kg/v3/dql"
        self.ontology_url = ontology_url or f"{kg_base}/kg/ontology"
        install_httpx_token_filter()
        self._retry_policy = resolve_retry_policy(retry)
        self._http = httpx.Client(
            timeout=check_timeout(timeout),
            headers={"User-Agent": f"diffbot-python/{__version__}"},
            cookies=no_cookies(),
            transport=transport,
        )

    def __enter__(self) -> "Diffbot":
        return self

    def __exit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def request(
        self,
        method: str,
        url: str,
        *,
        params: Optional[QueryParams] = None,
        headers: Optional[Dict[str, str]] = None,
        json: Optional[Any] = None,
        content: Optional[Union[str, bytes]] = None,
        data: Optional[Dict[str, Any]] = None,
        timeout: Optional[float] = None,
        retryable: bool = True,
        follow_redirects: Optional[bool] = None,
        stream: bool = False,
    ) -> httpx.Response:
        """Send a request through this client's transport (retry policy, timeout)
        and raise for a non-2xx status. Returns the raw :class:`httpx.Response`.

        With ``stream=True`` the response body is left unread on success — the
        caller must iterate it and call ``.close()``.
        """
        return _transport_request(
            self._http,
            self._retry_policy,
            method,
            url,
            params=params,
            headers=headers,
            json=json,
            content=content,
            data=data,
            timeout=timeout,
            retryable=retryable,
            follow_redirects=follow_redirects,
            stream=stream,
            token=self.token,
        )

    @overload
    def extract(
        self, url: str, api: Literal["analyze"] = "analyze", fmt: str = ..., **options: "Unpack[AnalyzeExtractOptions]"
    ) -> ExtractResponse: ...
    @overload
    def extract(
        self, url: str, api: Literal["article"], fmt: str = ..., **options: "Unpack[ArticleExtractOptions]"
    ) -> ArticleExtractResponse: ...
    @overload
    def extract(
        self, url: str, api: Literal["product"], fmt: str = ..., **options: "Unpack[ProductExtractOptions]"
    ) -> ProductExtractResponse: ...
    @overload
    def extract(
        self, url: str, api: Literal["discussion"], fmt: str = ..., **options: "Unpack[DiscussionExtractOptions]"
    ) -> DiscussionExtractResponse: ...
    @overload
    def extract(
        self, url: str, api: Literal["job"], fmt: str = ..., **options: "Unpack[JobExtractOptions]"
    ) -> JobExtractResponse: ...
    @overload
    def extract(
        self, url: str, api: Literal["image"], fmt: str = ..., **options: "Unpack[ImageExtractOptions]"
    ) -> ImageExtractResponse: ...
    @overload
    def extract(
        self, url: str, api: Literal["video"], fmt: str = ..., **options: "Unpack[VideoExtractOptions]"
    ) -> VideoExtractResponse: ...
    @overload
    def extract(
        self, url: str, api: Literal["list"], fmt: str = ..., **options: "Unpack[ListExtractOptions]"
    ) -> ListExtractResponse: ...
    @overload
    def extract(
        self, url: str, api: Literal["event"], fmt: str = ..., **options: "Unpack[EventExtractOptions]"
    ) -> EventExtractResponse: ...
    @overload
    def extract(self, url: str, api: str, fmt: str = ..., **options: "Unpack[CustomExtractOptions]") -> ExtractResponse: ...
    def extract(self, url: str, api: str = "analyze", fmt: str = "markdown", **options: Any) -> Any:
        """Extract structured content from a URL. Returns the raw Diffbot API response.

        Keyword options (all optional, additive): ``timeout`` (server-side fetch
        timeout in ms, default 30000; the transport timeout is raised to at least
        ``timeout + 10s``), ``mode`` (overrides the ``fmt="markdown"`` -> ``llm``
        mapping), ``fields`` (sequence of field names, comma-joined), ``fallback``,
        ``discussion``, ``paging``, ``max_pages``, ``natural_language``,
        ``summary_num_sentences``, ``max_tags``, ``tag_confidence``,
        ``category_confidence``, ``use_proxy``, and ``extra`` (a mapping of extra wire
        parameters, e.g. ``proxy``/``proxyAuth``). Which apply depends on ``api``.

        ``url`` is checked with :func:`diffbot.validate_extract_url`: it must be http(s)
        without credentials, and private, local and metadata hosts raise
        ``ValidationError``. Pass ``allow_private_urls=True`` (never sent to the API)
        here or to the client to allow private hosts in custom setups.

        ``api`` is a built-in or Custom API name: 1-100 letters, digits, ``-`` or ``_``.
        ``max_pages`` (or ``"all"``) and ``summary_num_sentences`` must be at least 1,
        ``max_tags`` at least 0, and the confidences from 0 to 1.
        """
        return _extract(self, url, api=api, fmt=fmt, **options)

    def ask(
        self,
        messages: List[ChatMessage],
        *,
        response_format: Optional[ResponseFormat] = None,
    ) -> Iterator[str]:
        """Stream a response from the Diffbot LLM RAG API.

        Pass ``response_format`` to constrain the output, e.g.
        ``{"type": "json_object"}`` or ``diffbot.json_schema_format(schema)``.
        """
        return _ask(self, messages, response_format=response_format)

    def ask_json(
        self,
        messages: List[ChatMessage],
        schema: Optional[Dict[str, Any]] = None,
        *,
        response_format: Optional[ResponseFormat] = None,
    ) -> Any:
        """Ask the Diffbot LLM and return the answer parsed as JSON.

        With ``schema`` (a JSON Schema dict) the model is constrained to it by
        grammar; without one it falls back to unconstrained JSON output.
        """
        return _ask_json(self, messages, schema, response_format=response_format)

    def research(
        self,
        query: Optional[str] = None,
        *,
        messages: Optional[List[ChatMessage]] = None,
        timeout: Optional[float] = None,
    ) -> ResearchResult:
        """Research a question with Diffbot Search Agent, which searches the web and the
        Knowledge Graph over several steps. Light questions take seconds; heavy ones can
        take minutes. ``result.answer`` is Markdown prose, not JSON, and there is no
        output format option.

        Pass either ``query`` (one user message) or ``messages`` (e.g. to ask a
        follow-up), not both.

        ``timeout`` defaults to 600 seconds, or the client's timeout if that is longer
        (``None`` on the client keeps no limit). As elsewhere in this SDK, it applies to
        each connection phase and each read, not to the total run time. The request is
        never retried, whatever the client's ``retry`` setting.
        """
        return _research(self, query, messages=messages, timeout=timeout)

    def crawl(self, site: str, **kwargs: Any) -> Iterator[CrawlEvent]:
        """Start a crawl job.

        For tools that can't block on a long crawl, use ``crawl(site, watch=False)``
        (the default), poll :meth:`crawl_get_job`, then fetch results with
        :meth:`crawl_download`.
        """
        return _crawl(self, site, **kwargs)

    def crawl_list_jobs(self) -> List[CrawlJob]:
        """List all crawler jobs for this token."""
        return _crawl_list_jobs(self)

    def crawl_get_job(self, job_name: str) -> CrawlJob:
        """Get a crawler job's record, or ``{}`` if no such job exists (the TypeScript SDK
        returns ``undefined`` there; Python keeps ``{}`` so ``job.get(...)`` stays safe)."""
        return _crawl_get_job(self, job_name)

    @overload
    def crawl_download(self, name: str, *, format: Literal["csv"], type: Optional[str] = ..., num: Optional[int] = ...) -> str: ...
    @overload
    def crawl_download(
        self, name: str, *, format: CrawlDownloadFormat = ..., type: Literal["urls"], num: Optional[int] = ...
    ) -> str: ...
    @overload
    def crawl_download(
        self, name: str, *, format: Literal["json"] = ..., type: Optional[str] = ..., num: Optional[int] = ...
    ) -> List[CrawlDataRecord]: ...
    @overload
    def crawl_download(
        self, name: str, *, format: CrawlDownloadFormat, type: Optional[str] = ..., num: Optional[int] = ...
    ) -> Union[str, List[CrawlDataRecord]]: ...
    def crawl_download(
        self,
        name: str,
        *,
        format: CrawlDownloadFormat = "json",
        type: Optional[str] = None,
        num: Optional[int] = None,
    ) -> Any:
        """Download a crawl job's results (``GET /v3/crawl/data``).

        ``format="json"`` (default) returns a list of records; ``format="csv"``
        returns the CSV text. ``type`` selects the report: ``"urls"`` is always CSV
        text, whatever ``format`` says. ``num`` caps the number of records. A JSON
        body that is not a list (e.g. an unknown job) raises ``JobError``.
        """
        return _crawl_download(self, name, format=format, type=type, num=num)

    def crawl_delete_job(self, job_name: str) -> None:
        """Delete a crawler job."""
        _crawl_delete_job(self, job_name)

    @overload
    def dql(
        self, query: str, *, size: int = ..., from_: int = ..., format: ExportFormat = ..., filter: Optional[str] = ..., exportspec: Optional[str] = ..., extra: Optional[Mapping[str, Any]] = ..., raw: Literal[True], **options: "Unpack[DqlOptions]"
    ) -> bytes: ...
    @overload
    def dql(
        self, query: str, *, size: int = ..., from_: int = ..., format: Literal["csv"], filter: Optional[str] = ..., exportspec: Optional[str] = ..., extra: Optional[Mapping[str, Any]] = ..., raw: Literal[False] = ..., **options: "Unpack[DqlOptions]"
    ) -> str: ...
    @overload
    def dql(
        self, query: str, *, size: int = ..., from_: int = ..., format: Literal["xls", "xlsx"], filter: Optional[str] = ..., exportspec: Optional[str] = ..., extra: Optional[Mapping[str, Any]] = ..., raw: Literal[False] = ..., **options: "Unpack[DqlOptions]"
    ) -> bytes: ...
    @overload
    def dql(
        self, query: str, *, size: int = ..., from_: int = ..., format: Literal["jsonl"], filter: Optional[str] = ..., exportspec: Optional[str] = ..., extra: Optional[Mapping[str, Any]] = ..., raw: Literal[False] = ..., **options: "Unpack[DqlOptions]"
    ) -> Iterator[DqlEntity]: ...
    @overload
    def dql(
        self, query: str, *, size: int = ..., from_: int = ..., format: Literal["json"] = ..., filter: Optional[str] = ..., exportspec: Optional[str] = ..., extra: Optional[Mapping[str, Any]] = ..., raw: Literal[False] = ..., **options: "Unpack[DqlOptions]"
    ) -> DqlResponse: ...
    @overload
    def dql(
        self, query: str, *, size: int = ..., from_: int = ..., format: ExportFormat = ..., filter: Optional[str] = ..., exportspec: Optional[str] = ..., extra: Optional[Mapping[str, Any]] = ..., raw: bool = ..., **options: "Unpack[DqlOptions]"
    ) -> Union[DqlResponse, str, bytes, Iterator[DqlEntity]]: ...
    def dql(
        self,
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
        """Run a DQL query against the Diffbot Knowledge Graph (sent as ``POST`` with a JSON body).

        Return type follows the arguments: ``DqlResponse`` for ``format="json"``
        (default); ``str`` for ``"csv"``; ``bytes`` for ``"xls"``/``"xlsx"`` or any
        format with ``raw=True`` (the undecoded response); an iterator of
        ``DqlEntity`` for ``"jsonl"``.

        Named options (all optional, sent in the POST body): ``type``
        (``"query"``/``"text"``/``"queryTextFallback"``/``"crawl"``; ``"crawl"`` searches
        crawl collections, selected with ``col``), ``filter_exclude``, ``exportseparator``,
        ``exportfile``, ``jsonmode``, ``non_canonical_facts``, ``no_dedup_articles`` and
        ``cluster``. ``extra`` holds any other body field, such as ``report`` or ``view``;
        naming one that has its own argument (or ``token``) there raises ``ValidationError``.

        ``size`` is 0 or more, or ``-1`` for all results; ``from_`` is 0 or more.

        ``search_archive=True`` also searches the archive (sent as ``searchArchive=1``
        in the query string); see :func:`diffbot.dql.needs_archive`.
        """
        return _dql(self, query, size=size, from_=from_, format=format, filter=filter, exportspec=exportspec, extra=extra, raw=raw,
            type=type, col=col, filter_exclude=filter_exclude, exportseparator=exportseparator,
            exportfile=exportfile, jsonmode=jsonmode, non_canonical_facts=non_canonical_facts,
            no_dedup_articles=no_dedup_articles, cluster=cluster, search_archive=search_archive,
        )

    def dql_parallel(self, queries: Sequence[Dict[str, Any]], *, workers: int = 8) -> List[Any]:
        """Run multiple DQL queries concurrently. Each item is a dict of dql() keyword args;
        each result's type follows that call, as for dql(). Results are in input order. If a
        query fails, the ones not yet started are not sent and the error is raised."""
        return _dql_parallel(self, queries, workers=workers)

    def dql_refresh_ontology(self, dest: pathlib.Path) -> None:
        """Download the Diffbot Knowledge Graph ontology and write it to dest."""
        _dql_refresh_ontology(self, dest)

    def dql_fetch_ontology(self) -> Ontology:
        """Download the ontology and return it as a queryable Ontology (no caching)."""
        return _dql_fetch_ontology(self)

    def dql_fetch_ontology_text(self) -> str:
        """Download the ontology and return the raw JSON text (no parsing, no caching)."""
        return _dql_fetch_ontology_text(self)

    def web_search(
        self,
        text: Union[str, Sequence[str]],
        *,
        num_results: Optional[int] = None,
        max_tokens: Optional[int] = None,
        snippet_length: Optional[SnippetLength] = None,
    ) -> WebSearchResponse:
        """Search the web via the Diffbot LLM web search API.

        text: one query string, or 1-5 strings (sent as repeated ``text=`` params);
        anything else raises ``ValidationError``. num_results and max_tokens must be at
        least 1.

        snippet_length (undocumented upstream; ``rerank`` is set internally): "short", "medium", "long" or "full" — how much of each
        page's matching content to return. Omit for the API default (long).
        "full" returns the whole stored page (reranking is disabled for it);
        use it with a url:<URL> query. Values are case-insensitive; anything else
        raises ``ValidationError``.
        """
        return _web_search(self, text, num_results=num_results, max_tokens=max_tokens, snippet_length=snippet_length)

    def account(self, days: Optional[int] = None) -> AccountResponse:
        """Account details and usage (``GET /v4/account``; free). ``days`` limits the usage window.

        The response includes ``token`` and ``childTokens``: never log or print it whole.
        """
        return _account(self, days)

    def verify_token(self) -> bool:
        """``True`` if the token is accepted, ``False`` on an auth failure (401/403).

        Calls :meth:`account` with ``days=1``. Any other failure (network, 5xx, rate
        limit) propagates rather than reading as "invalid token".
        """
        return _verify_token(self)

    def entities(self, text: str, *, lang: str = "auto") -> EntitiesResponse:
        """Identify and resolve entities and sentiment in text using the Diffbot NLP API.

        Entity IDs can be looked up in the Knowledge Graph via dql() using
        id:or("id1","id2","id3") — no type: declaration required.
        """
        return _entities(self, text, lang=lang)

    def nlp(
        self,
        text: str,
        *,
        fields: Optional[Sequence[NlpField]] = None,
        lang: str = "auto",
        format: NlpFormat = "plain text",
        document_type: Optional[str] = None,
        custom_summary: Optional[NlpCustomSummary] = None,
    ) -> NlpResponse:
        """Run the NL endpoint on a single document and return the requested ``fields``.

        fields: any of ``"entities"``, ``"sentiment"``, ``"facts"``, ``"records"``,
        ``"categories"``, ``"sentences"``, ``"language"``, ``"summary"``; omit for the API
        default (``entities,sentiment,facts,records,sentences``). format:
        ``"plain text"`` or ``"plain text with title"`` (title, two line breaks, body).
        document_type gives the model context; custom_summary
        ``{"max_number_of_sentences": 1..10}`` shapes the ``summary`` field.
        Multi-document batches are not supported; :meth:`entities` is unchanged.
        """
        return _nlp(self, text, fields=fields, lang=lang, format=format, document_type=document_type, custom_summary=custom_summary)


class DiffbotAsync:
    """Async client for Diffbot APIs.

    Example:
        >>> async with DiffbotAsync(token=os.getenv("DIFFBOT_API_TOKEN")) as db:
        ...     result = await db.extract("https://example.com")
    """

    def __init__(
        self,
        token: str,
        *,
        timeout: Optional[float] = DEFAULT_TIMEOUT,
        retry: Union[RetryPolicy, bool, None] = None,
        api_base: str = API_BASE,
        kg_base: str = KG_BASE,
        llm_base: str = LLM_BASE,
        nlp_base: str = NLP_HOST_BASE,
        analyze_url: Optional[str] = None,
        llm_url: Optional[str] = None,
        search_agent_url: Optional[str] = None,
        crawler_url: Optional[str] = None,
        web_search_url: Optional[str] = None,
        nlp_url: Optional[str] = None,
        dql_url: Optional[str] = None,
        ontology_url: Optional[str] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        allow_private_urls: bool = False,
    ):
        """See :class:`Diffbot` for the options."""
        self.token = require_token(token)
        self.allow_private_urls = allow_private_urls
        self.api_base = api_base
        self.kg_base = kg_base
        self.llm_base = llm_base
        self.nlp_base = nlp_base
        self.analyze_url = analyze_url or f"{api_base}/v3"
        self.crawler_url = crawler_url or f"{api_base}/v3/crawl"
        self.account_url = f"{api_base}/v4/account"
        self.llm_url = llm_url or f"{llm_base}/rag/v1/chat/completions"
        self.search_agent_url = search_agent_url or f"{llm_base}/v1/chat/completions"
        self.web_search_url = web_search_url or f"{llm_base}/api/v1/web_search"
        self.nlp_url = nlp_url or f"{nlp_base}/v1/"
        self.dql_url = dql_url or f"{kg_base}/kg/v3/dql"
        self.ontology_url = ontology_url or f"{kg_base}/kg/ontology"
        install_httpx_token_filter()
        self._retry_policy = resolve_retry_policy(retry)
        self._http = httpx.AsyncClient(
            timeout=check_timeout(timeout),
            headers={"User-Agent": f"diffbot-python/{__version__}"},
            cookies=no_cookies(),
            transport=transport,
        )

    async def __aenter__(self) -> "DiffbotAsync":
        return self

    async def __aexit__(
        self,
        exc_type: Optional[Type[BaseException]],
        exc: Optional[BaseException],
        tb: Optional[TracebackType],
    ) -> None:
        await self.close()

    async def close(self) -> None:
        await self._http.aclose()

    async def request(
        self,
        method: str,
        url: str,
        *,
        params: Optional[QueryParams] = None,
        headers: Optional[Dict[str, str]] = None,
        json: Optional[Any] = None,
        content: Optional[Union[str, bytes]] = None,
        data: Optional[Dict[str, Any]] = None,
        timeout: Optional[float] = None,
        retryable: bool = True,
        follow_redirects: Optional[bool] = None,
        stream: bool = False,
    ) -> httpx.Response:
        """Async twin of :meth:`Diffbot.request`."""
        return await _transport_request_async(
            self._http,
            self._retry_policy,
            method,
            url,
            params=params,
            headers=headers,
            json=json,
            content=content,
            data=data,
            timeout=timeout,
            retryable=retryable,
            follow_redirects=follow_redirects,
            stream=stream,
            token=self.token,
        )

    @overload
    async def extract(
        self, url: str, api: Literal["analyze"] = "analyze", fmt: str = ..., **options: "Unpack[AnalyzeExtractOptions]"
    ) -> ExtractResponse: ...
    @overload
    async def extract(
        self, url: str, api: Literal["article"], fmt: str = ..., **options: "Unpack[ArticleExtractOptions]"
    ) -> ArticleExtractResponse: ...
    @overload
    async def extract(
        self, url: str, api: Literal["product"], fmt: str = ..., **options: "Unpack[ProductExtractOptions]"
    ) -> ProductExtractResponse: ...
    @overload
    async def extract(
        self, url: str, api: Literal["discussion"], fmt: str = ..., **options: "Unpack[DiscussionExtractOptions]"
    ) -> DiscussionExtractResponse: ...
    @overload
    async def extract(
        self, url: str, api: Literal["job"], fmt: str = ..., **options: "Unpack[JobExtractOptions]"
    ) -> JobExtractResponse: ...
    @overload
    async def extract(
        self, url: str, api: Literal["image"], fmt: str = ..., **options: "Unpack[ImageExtractOptions]"
    ) -> ImageExtractResponse: ...
    @overload
    async def extract(
        self, url: str, api: Literal["video"], fmt: str = ..., **options: "Unpack[VideoExtractOptions]"
    ) -> VideoExtractResponse: ...
    @overload
    async def extract(
        self, url: str, api: Literal["list"], fmt: str = ..., **options: "Unpack[ListExtractOptions]"
    ) -> ListExtractResponse: ...
    @overload
    async def extract(
        self, url: str, api: Literal["event"], fmt: str = ..., **options: "Unpack[EventExtractOptions]"
    ) -> EventExtractResponse: ...
    @overload
    async def extract(self, url: str, api: str, fmt: str = ..., **options: "Unpack[CustomExtractOptions]") -> ExtractResponse: ...
    async def extract(self, url: str, api: str = "analyze", fmt: str = "markdown", **options: Any) -> Any:
        """Extract structured content from a URL. Returns the raw Diffbot API response.

        Keyword options (all optional, additive): ``timeout`` (server-side fetch
        timeout in ms, default 30000; the transport timeout is raised to at least
        ``timeout + 10s``), ``mode`` (overrides the ``fmt="markdown"`` -> ``llm``
        mapping), ``fields`` (sequence of field names, comma-joined), ``fallback``,
        ``discussion``, ``paging``, ``max_pages``, ``natural_language``,
        ``summary_num_sentences``, ``max_tags``, ``tag_confidence``,
        ``category_confidence``, ``use_proxy``, and ``extra`` (a mapping of extra wire
        parameters, e.g. ``proxy``/``proxyAuth``). Which apply depends on ``api``.

        ``url`` is checked with :func:`diffbot.validate_extract_url`: it must be http(s)
        without credentials, and private, local and metadata hosts raise
        ``ValidationError``. Pass ``allow_private_urls=True`` (never sent to the API)
        here or to the client to allow private hosts in custom setups.

        ``api`` is a built-in or Custom API name: 1-100 letters, digits, ``-`` or ``_``.
        ``max_pages`` (or ``"all"``) and ``summary_num_sentences`` must be at least 1,
        ``max_tags`` at least 0, and the confidences from 0 to 1.
        """
        return await _extract_async(self, url, api=api, fmt=fmt, **options)

    def ask(
        self,
        messages: List[ChatMessage],
        *,
        response_format: Optional[ResponseFormat] = None,
    ) -> AsyncIterator[str]:
        """Stream a response from the Diffbot LLM RAG API.

        Pass ``response_format`` to constrain the output, e.g.
        ``{"type": "json_object"}`` or ``diffbot.json_schema_format(schema)``.
        """
        # Returned as is: wrapping it in another generator would delay closing the stream.
        return _ask_async(self, messages, response_format=response_format)

    async def ask_json(
        self,
        messages: List[ChatMessage],
        schema: Optional[Dict[str, Any]] = None,
        *,
        response_format: Optional[ResponseFormat] = None,
    ) -> Any:
        """Ask the Diffbot LLM and return the answer parsed as JSON.

        With ``schema`` (a JSON Schema dict) the model is constrained to it by
        grammar; without one it falls back to unconstrained JSON output.
        """
        return await _ask_json_async(self, messages, schema, response_format=response_format)

    async def research(
        self,
        query: Optional[str] = None,
        *,
        messages: Optional[List[ChatMessage]] = None,
        timeout: Optional[float] = None,
    ) -> ResearchResult:
        """Async twin of :meth:`Diffbot.research`."""
        return await _research_async(self, query, messages=messages, timeout=timeout)

    def crawl(self, site: str, **kwargs: Any) -> AsyncIterator[CrawlEvent]:
        """Start a crawl job. Pass watch=True to poll until completion and yield URL_PROCESSED events."""
        return _crawl_async(self, site, **kwargs)

    async def crawl_list_jobs(self) -> List[CrawlJob]:
        """List all crawler jobs for this token."""
        return await _crawl_list_jobs_async(self)

    async def crawl_get_job(self, job_name: str) -> CrawlJob:
        """Get a crawler job's record, or ``{}`` if no such job exists (the TypeScript SDK
        returns ``undefined`` there; Python keeps ``{}`` so ``job.get(...)`` stays safe)."""
        return await _crawl_get_job_async(self, job_name)

    @overload
    async def crawl_download(self, name: str, *, format: Literal["csv"], type: Optional[str] = ..., num: Optional[int] = ...) -> str: ...
    @overload
    async def crawl_download(
        self, name: str, *, format: CrawlDownloadFormat = ..., type: Literal["urls"], num: Optional[int] = ...
    ) -> str: ...
    @overload
    async def crawl_download(
        self, name: str, *, format: Literal["json"] = ..., type: Optional[str] = ..., num: Optional[int] = ...
    ) -> List[CrawlDataRecord]: ...
    @overload
    async def crawl_download(
        self, name: str, *, format: CrawlDownloadFormat, type: Optional[str] = ..., num: Optional[int] = ...
    ) -> Union[str, List[CrawlDataRecord]]: ...
    async def crawl_download(
        self,
        name: str,
        *,
        format: CrawlDownloadFormat = "json",
        type: Optional[str] = None,
        num: Optional[int] = None,
    ) -> Any:
        """Download a crawl job's results (``GET /v3/crawl/data``).

        ``format="json"`` (default) returns a list of records; ``format="csv"``
        returns the CSV text. ``type`` selects the report: ``"urls"`` is always CSV
        text, whatever ``format`` says. ``num`` caps the number of records. A JSON
        body that is not a list (e.g. an unknown job) raises ``JobError``.
        """
        return await _crawl_download_async(self, name, format=format, type=type, num=num)

    async def crawl_delete_job(self, job_name: str) -> None:
        """Delete a crawler job."""
        await _crawl_delete_job_async(self, job_name)

    @overload
    async def dql(
        self, query: str, *, size: int = ..., from_: int = ..., format: ExportFormat = ..., filter: Optional[str] = ..., exportspec: Optional[str] = ..., extra: Optional[Mapping[str, Any]] = ..., raw: Literal[True], **options: "Unpack[DqlOptions]"
    ) -> bytes: ...
    @overload
    async def dql(
        self, query: str, *, size: int = ..., from_: int = ..., format: Literal["csv"], filter: Optional[str] = ..., exportspec: Optional[str] = ..., extra: Optional[Mapping[str, Any]] = ..., raw: Literal[False] = ..., **options: "Unpack[DqlOptions]"
    ) -> str: ...
    @overload
    async def dql(
        self, query: str, *, size: int = ..., from_: int = ..., format: Literal["xls", "xlsx"], filter: Optional[str] = ..., exportspec: Optional[str] = ..., extra: Optional[Mapping[str, Any]] = ..., raw: Literal[False] = ..., **options: "Unpack[DqlOptions]"
    ) -> bytes: ...
    @overload
    async def dql(
        self, query: str, *, size: int = ..., from_: int = ..., format: Literal["jsonl"], filter: Optional[str] = ..., exportspec: Optional[str] = ..., extra: Optional[Mapping[str, Any]] = ..., raw: Literal[False] = ..., **options: "Unpack[DqlOptions]"
    ) -> AsyncIterator[DqlEntity]: ...
    @overload
    async def dql(
        self, query: str, *, size: int = ..., from_: int = ..., format: Literal["json"] = ..., filter: Optional[str] = ..., exportspec: Optional[str] = ..., extra: Optional[Mapping[str, Any]] = ..., raw: Literal[False] = ..., **options: "Unpack[DqlOptions]"
    ) -> DqlResponse: ...
    @overload
    async def dql(
        self, query: str, *, size: int = ..., from_: int = ..., format: ExportFormat = ..., filter: Optional[str] = ..., exportspec: Optional[str] = ..., extra: Optional[Mapping[str, Any]] = ..., raw: bool = ..., **options: "Unpack[DqlOptions]"
    ) -> Union[DqlResponse, str, bytes, AsyncIterator[DqlEntity]]: ...
    async def dql(
        self,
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
        """Run a DQL query against the Diffbot Knowledge Graph (sent as ``POST`` with a JSON body).

        Return type follows the arguments: ``DqlResponse`` for ``format="json"``
        (default); ``str`` for ``"csv"``; ``bytes`` for ``"xls"``/``"xlsx"`` or any
        format with ``raw=True`` (the undecoded response); an iterator of
        ``DqlEntity`` for ``"jsonl"``.

        Named options (all optional, sent in the POST body): ``type``
        (``"query"``/``"text"``/``"queryTextFallback"``/``"crawl"``; ``"crawl"`` searches
        crawl collections, selected with ``col``), ``filter_exclude``, ``exportseparator``,
        ``exportfile``, ``jsonmode``, ``non_canonical_facts``, ``no_dedup_articles`` and
        ``cluster``. ``extra`` holds any other body field, such as ``report`` or ``view``;
        naming one that has its own argument (or ``token``) there raises ``ValidationError``.

        ``size`` is 0 or more, or ``-1`` for all results; ``from_`` is 0 or more.

        ``search_archive=True`` also searches the archive (sent as ``searchArchive=1``
        in the query string); see :func:`diffbot.dql.needs_archive`.
        """
        return await _dql_async(self, query, size=size, from_=from_, format=format, filter=filter, exportspec=exportspec, extra=extra, raw=raw,
            type=type, col=col, filter_exclude=filter_exclude, exportseparator=exportseparator,
            exportfile=exportfile, jsonmode=jsonmode, non_canonical_facts=non_canonical_facts,
            no_dedup_articles=no_dedup_articles, cluster=cluster, search_archive=search_archive,
        )

    async def dql_parallel(self, queries: Sequence[Dict[str, Any]], *, workers: int = 8) -> List[Any]:
        """Run multiple DQL queries concurrently. Each item is a dict of dql() keyword args;
        each result's type follows that call, as for dql(). Results are in input order. If a
        query fails, the ones not yet started are not sent and the error is raised."""
        return await _dql_parallel_async(self, queries, workers=workers)

    async def dql_fetch_ontology(self) -> Ontology:
        """Download the ontology and return it as a queryable Ontology (no caching)."""
        return await _dql_fetch_ontology_async(self)

    async def dql_fetch_ontology_text(self) -> str:
        """Download the ontology and return the raw JSON text (no parsing, no caching)."""
        return await _dql_fetch_ontology_text_async(self)

    async def dql_refresh_ontology(self, dest: pathlib.Path) -> None:
        """Download the Diffbot Knowledge Graph ontology and write it to dest."""
        await _dql_refresh_ontology_async(self, dest)

    async def web_search(
        self,
        text: Union[str, Sequence[str]],
        *,
        num_results: Optional[int] = None,
        max_tokens: Optional[int] = None,
        snippet_length: Optional[SnippetLength] = None,
    ) -> WebSearchResponse:
        """Search the web via the Diffbot LLM web search API.

        text: one query string, or 1-5 strings (sent as repeated ``text=`` params);
        anything else raises ``ValidationError``. num_results and max_tokens must be at
        least 1.

        snippet_length (undocumented upstream; ``rerank`` is set internally): "short", "medium", "long" or "full" — how much of each
        page's matching content to return. Omit for the API default (long).
        "full" returns the whole stored page (reranking is disabled for it);
        use it with a url:<URL> query. Values are case-insensitive; anything else
        raises ``ValidationError``.
        """
        return await _web_search_async(self, text, num_results=num_results, max_tokens=max_tokens, snippet_length=snippet_length)

    async def account(self, days: Optional[int] = None) -> AccountResponse:
        """Account details and usage (``GET /v4/account``; free). ``days`` limits the usage window.

        The response includes ``token`` and ``childTokens``: never log or print it whole.
        """
        return await _account_async(self, days)

    async def verify_token(self) -> bool:
        """``True`` if the token is accepted, ``False`` on an auth failure (401/403).

        Calls :meth:`account` with ``days=1``. Any other failure (network, 5xx, rate
        limit) propagates rather than reading as "invalid token".
        """
        return await _verify_token_async(self)

    async def entities(self, text: str, *, lang: str = "auto") -> EntitiesResponse:
        """Identify and resolve entities and sentiment in text using the Diffbot NLP API.

        Entity IDs can be looked up in the Knowledge Graph via dql() using
        id:or("id1","id2","id3") — no type: declaration required.
        """
        return await _entities_async(self, text, lang=lang)

    async def nlp(
        self,
        text: str,
        *,
        fields: Optional[Sequence[NlpField]] = None,
        lang: str = "auto",
        format: NlpFormat = "plain text",
        document_type: Optional[str] = None,
        custom_summary: Optional[NlpCustomSummary] = None,
    ) -> NlpResponse:
        """Run the NL endpoint on a single document and return the requested ``fields``.

        fields: any of ``"entities"``, ``"sentiment"``, ``"facts"``, ``"records"``,
        ``"categories"``, ``"sentences"``, ``"language"``, ``"summary"``; omit for the API
        default (``entities,sentiment,facts,records,sentences``). format:
        ``"plain text"`` or ``"plain text with title"`` (title, two line breaks, body).
        document_type gives the model context; custom_summary
        ``{"max_number_of_sentences": 1..10}`` shapes the ``summary`` field.
        Multi-document batches are not supported; :meth:`entities` is unchanged.
        """
        return await _nlp_async(self, text, fields=fields, lang=lang, format=format, document_type=document_type, custom_summary=custom_summary)
