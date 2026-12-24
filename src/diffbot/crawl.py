"""Diffbot Crawler API: start crawls, manage crawler jobs."""

import asyncio
import csv
import io
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import TYPE_CHECKING, Any, AsyncIterator, Dict, Iterator, List, Optional, Sequence, Tuple, Union

from ._decode import error_text, find_reported_error, json_object, load_json, raise_invalid
from ._numbers import check_integer, check_seconds
from ._url import validate_extract_url, validate_seeds
from .errors import JobError
from .types import CrawlDownloadFormat, CrawlJob

if TYPE_CHECKING:
    from .client import Diffbot, DiffbotAsync


class CrawlEventType(Enum):
    JOB_CREATED = "job_created"
    URL_PROCESSED = "url_processed"


@dataclass
class CrawlEvent:
    """An event yielded while a crawl is in flight."""
    event_type: CrawlEventType
    timestamp: str
    details: Dict[str, Any]


def crawl(
    client: "Diffbot",
    site: str,
    hops: int = 2,
    job_name: Optional[str] = None,
    max_to_crawl: int = 100,
    max_to_process: int = 100,
    restrict_domain: bool = True,
    api_url: str = "",
    crawl_delay: float = -1,
    url_crawl_pattern: Optional[str] = None,
    url_process_pattern: Optional[str] = None,
    obey_robots: Optional[bool] = None,
    use_proxies: Optional[bool] = None,
    custom_headers: Optional[Union[str, Sequence[str]]] = None,
    watch: bool = False,
    poll_interval: float = 2.0,
    *,
    url_crawl_regex: Optional[str] = None,
    url_process_regex: Optional[str] = None,
    page_process_pattern: Optional[str] = None,
    max_to_crawl_per_subdomain: Optional[int] = None,
    max_to_process_per_subdomain: Optional[int] = None,
    use_canonical: Optional[bool] = None,
    notify_webhook: Optional[str] = None,
    notify_email: Optional[str] = None,
) -> Iterator[CrawlEvent]:
    """Create a crawler job and yield a JOB_CREATED event. If watch=True, poll until
    completion and yield URL_PROCESSED events for each crawled URL.

    ``job_name`` must be at most 30 characters; the crawler answers an overlong name
    with HTTP 200 + ``errorCode`` 505 and creates nothing, which raises ``APIError``.

    Recommended pattern for tools that can't block on a long crawl: start with
    ``crawl(..., watch=False)``, poll :func:`crawl_get_job` until its
    ``jobStatus.status`` is terminal, then fetch results with :func:`crawl_download`.

    ``obey_robots``, ``use_proxies`` and ``use_canonical`` are tri-state: ``None`` (the
    default) omits the param so the API default applies; ``True``/``False`` send ``1``/``0``.

    Create options are sent as query params on the existing GET. ``custom_headers`` is
    one ``"Name: value"`` string or a sequence of them (sent as repeated params).
    Recurring-crawl admin (``repeat``, ``maxRounds``, ...) is not exposed.

    ``site`` is one URL, or several separated by whitespace. They and ``notify_webhook``
    are checked like the ``extract`` URL. The create request is never retried, because a
    failed one may still have started the crawl: check with :func:`crawl_list_jobs`.

    ``hops`` and the per-subdomain limits are 0 or more, or -1 for no limit;
    ``crawl_delay`` is 0 or more, or -1 for the API default; the other numbers are 0 or
    more."""
    job_name = job_name or _new_job_name()
    poll_interval = check_seconds("poll_interval", poll_interval)
    params = _build_crawl_params(
        client, job_name, site, max_to_crawl, max_to_process, hops, restrict_domain,
        api_url, crawl_delay, url_crawl_pattern, url_process_pattern,
        obey_robots, use_proxies, custom_headers,
        _named_create_options(
            client, url_crawl_regex, url_process_regex, page_process_pattern, max_to_crawl_per_subdomain,
            max_to_process_per_subdomain, use_canonical, notify_webhook, notify_email,
        ),
    )
    # A GET-shaped mutation: retrying it blindly could start the crawl twice.
    _check_changed(client.request("GET", client.crawler_url, params=params, retryable=False), client.token)

    yield CrawlEvent(
        event_type=CrawlEventType.JOB_CREATED,
        timestamp=datetime.now().isoformat(),
        details={"job_name": job_name},
    )

    if not watch:
        return

    seen_urls: set = set()

    while True:
        status_response = client.request(
            "GET",
            client.crawler_url,
            params={"token": client.token, "name": job_name},
        )
        status_code, message = _job_status(status_response, job_name, client.token)

        urls_csv = crawl_download(client, job_name, format="csv", type="urls")
        if urls_csv:
            for event in _parse_url_csv(urls_csv, seen_urls, job_name, client.token):
                yield event

        if status_code not in (0, 7):
            if "fail" in message.lower() or "error" in message.lower():
                raise JobError(job_name, f"Crawler job failed: {message}", token=client.token)
            break

        time.sleep(poll_interval)


def _new_job_name() -> str:
    """A different name on every call, within the crawler's limit of 30 characters."""
    return f"crawl-{int(time.time())}-{uuid.uuid4().hex[:12]}"


def _check_changed(response: Any, token: str) -> None:
    """Check that the crawler confirmed a create or delete. It reports some failures (e.g. a
    job name over 30 chars, errorCode 505) as HTTP 200 with ``errorCode``/``error`` in the
    body and changes nothing. The error keeps the real status, body and headers."""
    if not json_object(response, token):
        raise_invalid(response, "the crawler did not confirm the change", token)


def _jobs(response: Any, token: str) -> List[CrawlJob]:
    """The ``jobs`` list of a crawler response. An empty list is valid; a missing one isn't."""
    jobs = json_object(response, token).get("jobs")
    if not isinstance(jobs, list) or not all(isinstance(job, dict) for job in jobs):
        raise_invalid(response, "the response has no valid list of jobs", token)
    return jobs


def _job_status(response: Any, job_name: str, token: str) -> Tuple[int, str]:
    """The status code and message of the job being watched."""
    jobs = _jobs(response, token)
    if not jobs:
        raise JobError(job_name, "Crawler job not found while watching it", token=token)
    status: Any = jobs[0].get("jobStatus")
    code = status.get("status") if isinstance(status, dict) else None
    if not isinstance(code, int):
        raise_invalid(response, "the crawler job has no valid status", token)
    message = status.get("message")
    return code, message if isinstance(message, str) else ""


def _optional_limit(name: str, value: Optional[int]) -> Optional[int]:
    return None if value is None else check_integer(name, value, minimum=0, special=-1)


def _named_create_options(
    client: Any,
    url_crawl_regex: Optional[str],
    url_process_regex: Optional[str],
    page_process_pattern: Optional[str],
    max_to_crawl_per_subdomain: Optional[int],
    max_to_process_per_subdomain: Optional[int],
    use_canonical: Optional[bool],
    notify_webhook: Optional[str],
    notify_email: Optional[str],
) -> Dict[str, Any]:
    """Python names -> wire names for the S2 create options; ``None`` means "not set"."""
    return {
        "urlCrawlRegEx": url_crawl_regex,
        "urlProcessRegEx": url_process_regex,
        "pageProcessPattern": page_process_pattern,
        "maxToCrawlPerSubdomain": _optional_limit("max_to_crawl_per_subdomain", max_to_crawl_per_subdomain),
        "maxToProcessPerSubdomain": _optional_limit("max_to_process_per_subdomain", max_to_process_per_subdomain),
        "useCanonical": None if use_canonical is None else int(use_canonical),
        "notifyWebhook": None
        if notify_webhook is None
        else validate_extract_url(notify_webhook, allow_private_urls=client.allow_private_urls),
        "notifyEmail": notify_email,
    }


def _build_crawl_params(client: Any, job_name: str, site: str, max_to_crawl: int,
                        max_to_process: int, hops: int, restrict_domain: bool,
                        api_url: str, crawl_delay: float, url_crawl_pattern: Optional[str],
                        url_process_pattern: Optional[str], obey_robots: Optional[bool],
                        use_proxies: Optional[bool], custom_headers: Optional[Union[str, Sequence[str]]],
                        named: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    params: Dict[str, Any] = {
        "token": client.token,
        "name": job_name,
        "seeds": validate_seeds(site, allow_private_urls=client.allow_private_urls),
        "maxToCrawl": check_integer("max_to_crawl", max_to_crawl, minimum=0),
        "maxToProcess": check_integer("max_to_process", max_to_process, minimum=0),
        "maxHops": check_integer("hops", hops, minimum=0, special=-1),
        "restrictDomain": 1 if restrict_domain else 0,
    }
    if api_url:
        params["apiUrl"] = api_url
    if check_seconds("crawl_delay", crawl_delay, special=-1) != -1:
        params["crawlDelay"] = crawl_delay
    if url_crawl_pattern is not None:
        params["urlCrawlPattern"] = url_crawl_pattern
    if url_process_pattern is not None:
        params["urlProcessPattern"] = url_process_pattern
    # Tri-state flags: ``None`` leaves the API default; an explicit ``False`` must
    # reach the wire as ``0`` (e.g. ``obeyRobots=0`` to ignore robots.txt).
    if obey_robots is not None:
        params["obeyRobots"] = int(obey_robots)
    if use_proxies is not None:
        params["useProxies"] = int(use_proxies)
    if custom_headers:
        # a sequence becomes repeated ``customHeaders=`` params; a lone string stays a plain value
        params["customHeaders"] = custom_headers if isinstance(custom_headers, str) else list(custom_headers)
    if named:
        params.update({k: v for k, v in named.items() if v is not None})
    return params


def _parse_url_csv(text: str, seen_urls: set, job_name: str, token: str) -> List[CrawlEvent]:
    events = []
    problem = ""
    reader = csv.DictReader(io.StringIO(text))
    try:
        for row in reader:
            url = (row.get("Url") or "").strip('"')
            if url and url not in seen_urls:
                seen_urls.add(url)
                events.append(CrawlEvent(
                    event_type=CrawlEventType.URL_PROCESSED,
                    timestamp=row.get("Crawled Time") or datetime.now().isoformat(),
                    details={"url": url, "status": row.get("Crawl Status") or "unknown"},
                ))
    except csv.Error as exc:
        problem = str(exc)
    if problem:
        raise JobError(job_name, f"Crawler sent an unreadable URL report: {problem}", token=token)
    return events


async def crawl_async(
    client: "DiffbotAsync",
    site: str,
    hops: int = 2,
    job_name: Optional[str] = None,
    max_to_crawl: int = 100,
    max_to_process: int = 100,
    restrict_domain: bool = True,
    api_url: str = "",
    crawl_delay: float = -1,
    url_crawl_pattern: Optional[str] = None,
    url_process_pattern: Optional[str] = None,
    obey_robots: Optional[bool] = None,
    use_proxies: Optional[bool] = None,
    custom_headers: Optional[Union[str, Sequence[str]]] = None,
    watch: bool = False,
    poll_interval: float = 2.0,
    *,
    url_crawl_regex: Optional[str] = None,
    url_process_regex: Optional[str] = None,
    page_process_pattern: Optional[str] = None,
    max_to_crawl_per_subdomain: Optional[int] = None,
    max_to_process_per_subdomain: Optional[int] = None,
    use_canonical: Optional[bool] = None,
    notify_webhook: Optional[str] = None,
    notify_email: Optional[str] = None,
) -> AsyncIterator[CrawlEvent]:
    job_name = job_name or _new_job_name()
    poll_interval = check_seconds("poll_interval", poll_interval)
    params = _build_crawl_params(
        client, job_name, site, max_to_crawl, max_to_process, hops, restrict_domain,
        api_url, crawl_delay, url_crawl_pattern, url_process_pattern,
        obey_robots, use_proxies, custom_headers,
        _named_create_options(
            client, url_crawl_regex, url_process_regex, page_process_pattern, max_to_crawl_per_subdomain,
            max_to_process_per_subdomain, use_canonical, notify_webhook, notify_email,
        ),
    )
    # A GET-shaped mutation: retrying it blindly could start the crawl twice.
    _check_changed(await client.request("GET", client.crawler_url, params=params, retryable=False), client.token)

    yield CrawlEvent(
        event_type=CrawlEventType.JOB_CREATED,
        timestamp=datetime.now().isoformat(),
        details={"job_name": job_name},
    )

    if not watch:
        return

    seen_urls: set = set()

    while True:
        status_response = await client.request(
            "GET",
            client.crawler_url,
            params={"token": client.token, "name": job_name},
        )
        status_code, message = _job_status(status_response, job_name, client.token)

        urls_csv = await crawl_download_async(client, job_name, format="csv", type="urls")
        if urls_csv:
            for event in _parse_url_csv(urls_csv, seen_urls, job_name, client.token):
                yield event

        if status_code not in (0, 7):
            if "fail" in message.lower() or "error" in message.lower():
                raise JobError(job_name, f"Crawler job failed: {message}", token=client.token)
            break

        await asyncio.sleep(poll_interval)


async def crawl_list_jobs_async(client: "DiffbotAsync") -> List[CrawlJob]:
    response = await client.request("GET", client.crawler_url, params={"token": client.token})
    return _jobs(response, client.token)


async def crawl_get_job_async(client: "DiffbotAsync", job_name: str) -> CrawlJob:
    response = await client.request(
        "GET",
        client.crawler_url,
        params={"token": client.token, "name": job_name},
    )
    jobs = _jobs(response, client.token)
    return jobs[0] if jobs else {}


async def crawl_delete_job_async(client: "DiffbotAsync", job_name: str) -> None:
    # A GET-shaped mutation: retrying it blindly risks issuing the delete twice.
    response = await client.request(
        "GET",
        client.crawler_url,
        params={"token": client.token, "name": job_name, "delete": 1},
        retryable=False,
    )
    _check_changed(response, client.token)


def crawl_list_jobs(client: "Diffbot") -> List[CrawlJob]:
    response = client.request("GET", client.crawler_url, params={"token": client.token})
    return _jobs(response, client.token)


def crawl_get_job(client: "Diffbot", job_name: str) -> CrawlJob:
    response = client.request(
        "GET",
        client.crawler_url,
        params={"token": client.token, "name": job_name},
    )
    jobs = _jobs(response, client.token)
    return jobs[0] if jobs else {}


def crawl_delete_job(client: "Diffbot", job_name: str) -> None:
    # A GET-shaped mutation: retrying it blindly risks issuing the delete twice.
    response = client.request(
        "GET",
        client.crawler_url,
        params={"token": client.token, "name": job_name, "delete": 1},
        retryable=False,
    )
    _check_changed(response, client.token)


def _download_params(client: Any, name: str, format: CrawlDownloadFormat, type: Optional[str], num: Optional[int]) -> Dict[str, Any]:
    params: Dict[str, Any] = {"token": client.token, "name": name}
    if format == "csv":
        params["format"] = "csv"
    if type is not None:
        params["type"] = type
    if num is not None:
        params["num"] = check_integer("num", num, minimum=1)
    return params


def _decode_download(name: str, response: Any, format: CrawlDownloadFormat, type: Optional[str], token: str) -> Any:
    # The ``urls`` report is always CSV text, whatever ``format`` says.
    if format == "csv" or type == "urls":
        data = find_reported_error(response.content)
        if data is None:
            return response.text
    elif not response.content.strip():
        return []
    else:
        data = load_json(response, token)
        if isinstance(data, list):
            return data
    # e.g. ``{"errorCode": ..., "error": ...}`` for an unknown job
    error = (error_text(data) or data.get("errorCode")) if isinstance(data, dict) else ""
    raise JobError(name, f"Crawl data download failed: {error or 'unexpected response'}", token=token)


# The public, overloaded signatures live on ``Diffbot.crawl_download`` /
# ``DiffbotAsync.crawl_download`` (``format="csv"`` -> ``str``, else records).
def crawl_download(
    client: "Diffbot",
    name: str,
    *,
    format: CrawlDownloadFormat = "json",
    type: Optional[str] = None,
    num: Optional[int] = None,
) -> Any:
    response = client.request(
        "GET",
        f"{client.crawler_url}/data",
        params=_download_params(client, name, format, type, num),
        follow_redirects=True,
    )
    return _decode_download(name, response, format, type, client.token)


async def crawl_download_async(
    client: "DiffbotAsync",
    name: str,
    *,
    format: CrawlDownloadFormat = "json",
    type: Optional[str] = None,
    num: Optional[int] = None,
) -> Any:
    response = await client.request(
        "GET",
        f"{client.crawler_url}/data",
        params=_download_params(client, name, format, type, num),
        follow_redirects=True,
    )
    return _decode_download(name, response, format, type, client.token)
