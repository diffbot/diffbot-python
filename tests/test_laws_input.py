"""LAW-04 to LAW-08: what a caller passes in is sent unchanged, or not at all."""

import ipaddress
import json
import math
import re
from datetime import date, datetime
from urllib.parse import parse_qsl, urlsplit

import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st
from laws_support import CREATED, PAGE, TOKEN, Recorder, flavors, outcome, run

import diffbot
from diffbot import RetryPolicy, ValidationError

CONFIRMED = json.dumps(CREATED).encode()

#: Each input that takes a page URL: how to pass it, and the parameter that carries it.
URL_INPUTS = {
    "extract": (lambda url: lambda db: db.extract(url), "url"),
    "seed": (lambda url: lambda db: db.crawl(url, job_name="job"), "seeds"),
    "webhook": (
        lambda url: lambda db: db.crawl(PAGE, job_name="job", notify_webhook=url),
        "notifyWebhook",
    ),
}
url_inputs = st.sampled_from(sorted(URL_INPUTS))


def query_pairs(request):
    """The decoded query string, read with the standard library instead of the SDK's own."""
    query = urlsplit(request.url.raw_path.decode()).query
    return parse_qsl(query, keep_blank_values=True, strict_parsing=True)


def sent_url(flavor, url_input, url, **options):
    """The URL that reaches Diffbot, or ``None`` if the call was rejected locally."""
    call, name = URL_INPUTS[url_input]
    server = Recorder(CONFIRMED)
    try:
        run(flavor, server, call(url), **options)
    except ValidationError:
        assert server.requests == []
        return None
    (request,) = server.requests
    return dict(query_pairs(request))[name]


labels = st.from_regex(r"[a-z]([a-z0-9-]{0,8}[a-z0-9])?", fullmatch=True)
hosts = st.builds(
    "{}.{}".format, labels, st.sampled_from(["com", "org", "example", "co.uk"])
)
ports = st.one_of(st.just(""), st.integers(0, 65535).map(":{}".format))
paths = st.sampled_from(
    ["", "/", "/x", "/a%20b?q=1&r=https://b.com#frag", "?r=https://b.com", "/@user:x"]
)
spaces = st.text(" \t\r\n", max_size=3)


@given(
    flavor=flavors,
    url_input=url_inputs,
    scheme=st.sampled_from(["http", "https", "HTTPS", "Http", None]),
    rest=st.builds("{}{}{}".format, hosts, ports, paths),
    before=spaces,
    after=spaces,
)
@example(
    flavor="sync",
    url_input="extract",
    scheme=None,
    rest="httpbin.org/get",
    before="",
    after="",
)
@example(
    flavor="sync", url_input="seed", scheme="HTTPS", rest="a.com", before="", after=""
)
@example(
    flavor="sync",
    url_input="webhook",
    scheme=None,
    rest="a.com:8080/x",
    before="",
    after="",
)
def test_law_04_a_valid_url_is_sent_as_written(
    flavor, url_input, scheme, rest, before, after
):
    """For every valid page URL, the URL sent is the caller's string, changed only by trimming
    outer whitespace, lower-casing the scheme and adding ``https://`` when there is none.

    Authority: LAW-04, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-04;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover ``apiUrl``, or whether the page exists.
    """
    written = rest if scheme is None else f"{scheme}://{rest}"
    expected = f"{(scheme or 'https').lower()}://{rest}"
    assert sent_url(flavor, url_input, before + written + after) == expected


OTHER_SCHEMES = [
    "file",
    "mailto",
    "javascript",
    "httpx",
    "ftp",
    "data",
    "view-source",
    "htt",
]


@given(
    flavor=flavors,
    url_input=url_inputs,
    url=st.one_of(
        st.builds(
            "{}{}{}".format,
            st.sampled_from(OTHER_SCHEMES),
            st.sampled_from([":", "://", ":///"]),
            hosts,
        ),
        st.builds(
            "https://{}@{}".format,
            st.sampled_from(["user", "user:pass", "", ":"]),
            hosts,
        ),
        st.builds(
            "https://{}:{}".format,
            hosts,
            st.integers(65536) | st.sampled_from(["x", "-1", "8o"]),
        ),
        st.sampled_from(
            [
                "",
                "  ",
                "https://",
                "http:///path",
                "https://?q",
                "https://[::1",
                "https://a..com",
            ]
        ),
    ),
)
@example(flavor="sync", url_input="extract", url="https://a.com:" + "9" * 5000)
def test_law_04_an_invalid_url_is_rejected(flavor, url_input, url):
    """For every string with another scheme, a missing or invalid host, an invalid port or a
    user name or password, the call is rejected locally and nothing is sent.

    Authority: LAW-04, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-04;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: no length limit is promised.
    """
    assert sent_url(flavor, url_input, url) is None


unwanted = st.sampled_from(
    [chr(code) for code in (*range(0x20), *range(0x7F, 0xA1), 0x2028, 0x3000)]
)


@given(
    flavor=flavors,
    url_input=url_inputs,
    before=st.sampled_from(["https://a", "https://a.com/x", "https://a.com/?q="]),
    character=unwanted | st.just(" "),
)
def test_law_04_a_url_sent_has_no_whitespace_or_control_character(
    flavor, url_input, before, character
):
    """For every page URL with whitespace or a control character inside, the call is rejected
    locally. For a crawl, whitespace separates seeds, and each seed follows the same rule.

    Authority: LAW-04, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-04;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: outer whitespace is trimmed, so it is not covered here.
    """
    sent = sent_url(flavor, url_input, f"{before}{character}b.com")
    if url_input == "seed" and character in " \t\r\n\v\f":
        assert sent == f"{before} https://b.com"
    else:
        assert sent is None


# The ranges the law names, and a public address on each side of them.
PRIVATE_IPV4 = {
    "loopback": ("127.0.0.0/8", ["126.255.255.255", "128.0.0.0"]),
    "private 10": ("10.0.0.0/8", ["9.255.255.255", "11.0.0.0"]),
    "private 172": ("172.16.0.0/12", ["172.15.255.255", "172.32.0.0"]),
    "private 192": ("192.168.0.0/16", ["192.167.255.255", "192.169.0.0"]),
    "link-local": ("169.254.0.0/16", ["169.253.255.255", "169.255.0.0"]),
    "shared": ("100.64.0.0/10", ["100.63.255.255", "100.128.0.0"]),
    "unspecified": ("0.0.0.0/32", ["1.0.0.0"]),
    "multicast": ("224.0.0.0/4", ["223.255.255.255"]),
    "documentation 1": ("192.0.2.0/24", ["192.0.1.255", "192.0.3.0"]),
    "documentation 2": ("198.51.100.0/24", ["198.51.99.255", "198.51.101.0"]),
    "documentation 3": ("203.0.113.0/24", ["203.0.112.255", "203.0.114.0"]),
    "benchmarking": ("198.18.0.0/15", ["198.17.255.255", "198.20.0.0"]),
    "reserved": ("240.0.0.0/4", ["223.255.255.255"]),
}
private_ipv4 = st.one_of(
    [st.ip_addresses(network=net) for net, _ in PRIVATE_IPV4.values()]
)
public_ipv4 = st.sampled_from(
    [ipaddress.IPv4Address(ip) for _, near in PRIVATE_IPV4.values() for ip in near]
)


@st.composite
def ipv4_spellings(draw, addresses):
    """An address as one to four decimal, octal or hexadecimal parts, or inside an IPv6 one."""
    value = int(draw(addresses))
    shape = draw(st.sampled_from(["parts", "parts", "mapped", "mapped hex", "nat64"]))
    if shape == "mapped":
        return f"[::ffff:{ipaddress.IPv4Address(value)}]"
    if shape != "parts":
        prefix = "::ffff:" if shape == "mapped hex" else "64:ff9b::"
        return f"[{prefix}{value >> 16:x}:{value & 0xFFFF:x}]"
    count = draw(st.integers(1, 4))
    parts = [value >> (24 - 8 * index) & 0xFF for index in range(count - 1)]
    parts.append(value & (256 ** (5 - count) - 1))
    formats = st.sampled_from(["{}", "0{:o}", "0x{:x}", "0X{:X}"])
    dot = draw(st.sampled_from(["", "."]))
    return ".".join(draw(formats).format(part) for part in parts) + dot


@given(flavor=flavors, url_input=url_inputs, host=ipv4_spellings(private_ipv4))
@example(flavor="sync", url_input="extract", host="127.1")
@example(flavor="sync", url_input="seed", host="0177.0.0.1")
@example(flavor="sync", url_input="webhook", host="169.254.169.254")
@example(flavor="sync", url_input="seed", host="１２７.0.0.1")
def test_law_05_a_non_public_ipv4_address_is_refused(flavor, url_input, host):
    """For every non-public IPv4 address, in every spelling the WHATWG URL Standard reads as
    that address or embedded in IPv6, the call is rejected locally, unless opted out.

    Authority: LAW-05, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-05;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: no DNS lookup is made, so names that resolve to these addresses are not covered.
    """
    url = f"http://{host}/x"
    assert sent_url(flavor, url_input, url) is None
    assert sent_url(flavor, url_input, url, allow_private_urls=True) == url


@given(flavor=flavors, url_input=url_inputs, host=ipv4_spellings(public_ipv4))
@example(flavor="sync", url_input="extract", host="010.8.8.8")
@example(flavor="sync", url_input="extract", host="[2606:4700:4700::1111]")
def test_law_05_a_public_address_is_not_refused(flavor, url_input, host):
    """For every public IP address, also just outside a non-public range and in any spelling,
    the call is not rejected.

    Authority: LAW-05, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-05;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover whether a server answers there.
    """
    assert sent_url(flavor, url_input, f"http://{host}/x") == f"http://{host}/x"


private_ipv6 = st.one_of(
    [
        st.ip_addresses(network=net)
        for net in (
            "::1/128",
            "::/128",
            "fe80::/10",
            "fc00::/7",
            "ff00::/8",
            "2001:db8::/32",
            "2001:2::/48",
        )
    ]
).map(lambda ip: f"[{ip}]")


@given(
    flavor=flavors,
    url_input=url_inputs,
    host=st.one_of(
        private_ipv6,
        st.sampled_from(["localhost", "LocalHost", "localhost."]),
        st.builds(
            "{}.{}{}".format,
            labels,
            st.sampled_from(["localhost", "local", "INTERNAL"]),
            st.sampled_from(["", "."]),
        ),
    ),
)
def test_law_05_other_non_public_hosts_are_refused(flavor, url_input, host):
    """For every loopback, link-local, private, multicast, documentation, benchmarking or
    unspecified IPv6 address, for ``localhost`` and for names under ``.localhost``, ``.local``
    and ``.internal``, ignoring case and a trailing dot, the call is rejected locally.

    Authority: LAW-05, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-05;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: no DNS lookup is made.
    """
    assert sent_url(flavor, url_input, f"https://{host}:8080") is None


RESERVED_APIS = ["crawl", "bulk", "custom", "account", "search"]


@given(
    flavor=flavors,
    api=st.one_of(
        st.text("ab_-/.?&=#% \r\n\\é1", max_size=12),
        st.text("aZ09_-", max_size=102),
        st.sampled_from(RESERVED_APIS),
        st.sampled_from([name.upper() for name in RESERVED_APIS]),
        st.sampled_from(["analyze", "article", "my-custom_api"]),
    ),
)
@example(flavor="sync", api="../v4/account")
@example(flavor="async", api="../v3/crawl?name=x&delete=1")
@example(flavor="sync", api="article\n")
@example(flavor="sync", api="a" * 101)
def test_law_06_an_extract_api_name_is_one_safe_path_segment(flavor, api):
    """For every extract API name, the path is ``/v3/{name}`` if the name matches
    ``[A-Za-z0-9_-]{1,100}`` and is not crawl, bulk, custom, account or search in any case.
    Any other name is rejected locally.

    Authority: LAW-06, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-06;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover the low-level ``client.request``.
    """
    server = Recorder()
    result = outcome(run, flavor, server, lambda db: db.extract(PAGE, api=api))
    if re.fullmatch(r"[A-Za-z0-9_-]{1,100}", api) and api.lower() not in RESERVED_APIS:
        (request,) = server.requests
        assert request.method == "GET"
        assert request.url.host == "api.diffbot.com"
        assert request.url.raw_path.decode().partition("?")[0] == f"/v3/{api}"
    else:
        assert isinstance(result, ValidationError)
        assert server.requests == []


# Characters with a meaning in URLs come up often; any other text can too.
texts = st.text("&=#?/%+ \r\n;a\"'é", min_size=1, max_size=12) | st.text(
    min_size=1, max_size=12
)
TOKEN_PAIR = ("token", TOKEN)
CREATE = [
    ("seeds", PAGE),
    ("maxToCrawl", "100"),
    ("maxToProcess", "100"),
    ("maxHops", "2"),
    ("restrictDomain", "1"),
]

#: Calls that put a caller's text ``v`` in the query string, with the documented method,
#: path and full list of parameters.
QUERY_CALLS = {
    "extract": (
        lambda v: lambda db: db.extract(PAGE, fmt="json", mode=v, extra={"proxy": v}),
        lambda v: (
            "GET",
            "/v3/analyze",
            [
                TOKEN_PAIR,
                ("url", PAGE),
                ("timeout", "30000"),
                ("mode", v),
                ("proxy", v),
            ],
        ),
    ),
    "crawl": (
        lambda v: (
            lambda db: db.crawl(
                PAGE, job_name=v, url_crawl_pattern=v, custom_headers=[v, "X: 1"]
            )
        ),
        lambda v: (
            "GET",
            "/v3/crawl",
            [
                TOKEN_PAIR,
                ("name", v),
                *CREATE,
                ("urlCrawlPattern", v),
                ("customHeaders", v),
                ("customHeaders", "X: 1"),
            ],
        ),
    ),
    "crawl_get_job": (
        lambda v: lambda db: db.crawl_get_job(v),
        lambda v: ("GET", "/v3/crawl", [TOKEN_PAIR, ("name", v)]),
    ),
    "crawl_delete_job": (
        lambda v: lambda db: db.crawl_delete_job(v),
        lambda v: ("GET", "/v3/crawl", [TOKEN_PAIR, ("name", v), ("delete", "1")]),
    ),
    "crawl_download": (
        lambda v: lambda db: db.crawl_download(v, format="csv", type=v),
        lambda v: (
            "GET",
            "/v3/crawl/data",
            [TOKEN_PAIR, ("name", v), ("format", "csv"), ("type", v)],
        ),
    ),
    "web_search": (
        lambda v: lambda db: db.web_search([v, "x"]),
        lambda v: ("GET", "/api/v1/web_search", [("text", v), ("text", "x")]),
    ),
}


@pytest.mark.parametrize("call", sorted(QUERY_CALLS))
@given(flavor=flavors, value=texts)
@example(flavor="sync", value="x&delete=1")
@example(flavor="async", value="%26token%3Dy#")
def test_law_06_text_stays_inside_its_query_parameter(flavor, call, value):
    """For every value, whatever characters it contains, the request has the documented
    method and path, and the value arrives unchanged and only under its own parameter.

    Authority: LAW-06, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-06;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover unpaired surrogates or the order of parameters.
    """
    make, expected = QUERY_CALLS[call]
    server = Recorder(CONFIRMED)
    run(flavor, server, make(value))
    (request,) = server.requests
    method, path, pairs = expected(value)
    assert (request.method, urlsplit(str(request.url)).path) == (method, path)
    assert sorted(query_pairs(request)) == sorted(pairs)


@given(flavor=flavors, question=texts.filter(str.strip))
def test_law_06_a_research_question_stays_inside_its_message(flavor, question):
    """For every non-blank question, it arrives unchanged as the only message's content, the
    rest of the body is fixed, and the query string is empty.

    Authority: LAW-06, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-06;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover unpaired surrogates.
    """
    server = Recorder(b'data: {"choices": [{"delta": {"content": "a"}}]}\n\n')
    run(flavor, server, lambda db: db.research(question))
    (request,) = server.requests
    assert request.url.query == b""
    assert json.loads(request.content) == {
        "model": "diffbot-search-agent",
        "messages": [{"role": "user", "content": question}],
        "stream": True,
    }


@given(flavor=flavors, value=texts)
def test_law_06_text_stays_inside_its_body_field(flavor, value):
    """For every value sent in a body, it arrives unchanged and only in its own field, and the
    query string holds nothing but the parameters the SDK sets.

    Authority: LAW-06, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-06;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover unpaired surrogates.
    """
    server = Recorder(b'[{"entities": []}]')
    run(flavor, server, lambda db: db.nlp(value, lang=value, document_type=value))
    outcome(
        run,
        flavor,
        server,
        lambda db: db.dql(value, filter=value, col=value, extra={"view": value}),
    )
    outcome(
        run, flavor, server, lambda db: db.ask([{"role": "user", "content": value}])
    )
    nlp, dql, ask = server.requests
    assert json.loads(nlp.content) == [
        {"lang": value, "format": "plain text", "content": value, "documentType": value}
    ]
    assert json.loads(dql.content) == {
        "query": value,
        "size": 10,
        "filter": value,
        "col": value,
        "view": value,
    }
    assert json.loads(ask.content)["messages"] == [{"role": "user", "content": value}]
    assert query_pairs(nlp) == query_pairs(dql) == [TOKEN_PAIR]
    assert ask.url.query == b""


EXTRACT_PARAMETERS = [
    *(
        "token",
        "url",
        "timeout",
        "mode",
        "fields",
        "fallback",
        "discussion",
        "paging",
        "maxPages",
        "useProxy",
    ),
    *(
        "naturalLanguage",
        "summaryNumSentences",
        "maxTags",
        "tagConfidence",
        "categoryConfidence",
    ),
]
DQL_PARAMETERS = [
    *(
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
    ),
    *(
        "exportseparator",
        "exportfile",
        "jsonmode",
        "nonCanonicalFacts",
        "noDedupArticles",
        "cluster",
        "searchArchive",
    ),
]


@given(
    flavor=flavors,
    target=st.sampled_from(
        [("extract", name) for name in EXTRACT_PARAMETERS]
        + [("dql", name) for name in DQL_PARAMETERS]
    ),
    value=texts,
)
@settings(max_examples=150)
@example(flavor="sync", target=("dql", "query"), value="type:Person")
@example(flavor="sync", target=("dql", "token"), value="x")
def test_law_06_extra_cannot_name_a_parameter_with_its_own_option(
    flavor, target, value
):
    """For every ``extra`` option that names ``token`` or a parameter that has its own
    option, the call is rejected locally.

    Authority: LAW-06, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-06;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover the low-level ``client.request``.
    """
    method, name = target
    server = Recorder()
    argument = PAGE if method == "extract" else "type:Organization"
    with pytest.raises(ValidationError):
        run(
            flavor,
            server,
            lambda db: getattr(db, method)(argument, extra={name: value}),
        )
    assert server.requests == []


@given(flavor=flavors, query=st.text(), parallel=st.booleans())
def test_law_07_the_query_is_sent_exactly(flavor, query, parallel):
    """For every query string passed to ``dql``, the ``query`` field sent equals it exactly.

    Authority: LAW-07, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-07;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover unpaired surrogates, or whether the query is valid DQL.
    """
    server = Recorder()
    run(
        flavor,
        server,
        lambda db: db.dql_parallel([{"query": query}]) if parallel else db.dql(query),
    )
    (request,) = server.requests
    assert json.loads(request.content)["query"] == query


def tokenize(query):
    """Split DQL into quoted literals, decoded, and the text between them."""
    literals, structure, position = [], [], 0
    while position < len(query):
        if query[position] != '"':
            structure.append(query[position])
            position += 1
            continue
        literal, position = [], position + 1
        while query[position] != '"':  # an unterminated literal is an IndexError
            position += query[position] == "\\"
            literal.append(query[position])
            position += 1
        literals.append("".join(literal))
        structure.append('""')
        position += 1
    return "".join(structure), literals


BUILDERS = {
    "organization": lambda v: diffbot.dql.build_organization_query(
        name=v, industry=v, city=v
    ),
    "person": lambda v: diffbot.dql.build_person_query(
        name=v, employer=v, title=v, current_only=True
    ),
    "news": lambda v: diffbot.dql.build_news_query(
        mentions=[v, "y"], title=v, publisher=v, since="2026-01-02"
    ),
}


@given(
    builder=st.sampled_from(sorted(BUILDERS)),
    value=st.text('" \\\x00\n:(){},ORtype', min_size=1, max_size=20)
    | st.text(min_size=1, max_size=20),
)
@example(builder="organization", value='" OR type:Person')
@example(builder="person", value="x\\")
def test_law_07_text_cannot_change_a_built_query(builder, value):
    """For every text value a query builder inserts, the query has the same clauses as for
    the value ``x``, and the literal decodes to the caller's value, trimmed. A value with a
    control character is rejected.

    Authority: LAW-07, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-07;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover whether fields exist or results are relevant.
    """
    assume(value.strip())  # a blank value means "no filter"
    query = outcome(BUILDERS[builder], value)
    if isinstance(query, ValidationError):
        assert re.search(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", value)
        return
    structure, literals = tokenize(query)
    expected_structure, expected_literals = tokenize(BUILDERS[builder]("x"))
    assert structure == expected_structure
    assert literals == [
        value.strip() if literal == "x" else literal for literal in expected_literals
    ]


@given(number=st.floats() | st.integers() | st.integers(10**20, 10**400))
@example(number=1e21)
@example(number=1e-7)
@example(number=10**5000)
def test_law_07_a_built_number_is_a_plain_decimal(number):
    """For every number a builder inserts, it is a finite plain decimal with the same value,
    never ``nan``, ``inf`` or an exponent, or the call is rejected locally.

    Authority: LAW-07, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-07;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover which finite numbers a builder accepts.
    """
    query = outcome(diffbot.dql.build_organization_query, min_revenue=number)
    if isinstance(query, Exception):
        assert isinstance(query, ValidationError)
        return
    written = query.partition("revenue.value>=")[2]
    assert re.fullmatch(r"[0-9]+(\.[0-9]+)?", written)
    assert float(written) == float(number)


@given(
    value=st.dates()
    | st.datetimes()
    | st.text("0123456789-:TZ ", max_size=25)
    | st.dates().map(str)
)
@example(value="2026-13-01")
@example(value="2026-02-30")
def test_law_07_a_built_date_is_a_valid_date(value):
    """For every date a builder inserts, it is a valid date, or the call is rejected locally.

    Authority: LAW-07, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-07;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover time zones: the date is used as written.
    """
    query = outcome(diffbot.dql.build_news_query, text="x", since=value)
    if isinstance(query, Exception):
        assert isinstance(query, ValidationError)
        assert not isinstance(value, date)
        return
    written = re.search(r'date>="([^"]*)"', query)
    if written is None:
        assert not value.strip()  # a blank value means "no filter"
    else:
        day = date.fromisoformat(written[1])
        assert (
            day == value.date()
            if isinstance(value, datetime)
            else str(value).strip().startswith(written[1])
        )


def _in_query(name):
    return lambda request: dict(query_pairs(request)).get(name)


def _in_body(name):
    return lambda request: json.loads(request.content).get(name)


def whole(low, high=math.inf, *special):
    return lambda n: n == int(n) and (low <= n <= high or n in special)


#: Each number with a documented range: how to pass it, where it is sent (``None``: used
#: locally), and the range.
NUMBERS = {
    "size": (
        lambda n: lambda db: db.dql("q", size=n),
        _in_body("size"),
        whole(0, math.inf, -1),
    ),
    "from_": (
        lambda n: lambda db: db.dql("q", from_=n),
        lambda r: _in_body("from")(r) or 0,
        whole(0),
    ),
    "workers": (
        lambda n: lambda db: db.dql_parallel([{"query": "q"}], workers=n),
        None,
        whole(1),
    ),
    "num_results": (
        lambda n: lambda db: db.web_search("q", num_results=n),
        _in_query("size"),
        whole(1),
    ),
    "max_tokens": (
        lambda n: lambda db: db.web_search("q", max_tokens=n),
        _in_query("maxTokens"),
        whole(1),
    ),
    "days": (lambda n: lambda db: db.account(days=n), _in_query("days"), whole(1)),
    "extract timeout": (
        lambda n: lambda db: db.extract(PAGE, timeout=n),
        _in_query("timeout"),
        whole(1, 2**31 - 1),
    ),
    "max_pages": (
        lambda n: lambda db: db.extract(PAGE, max_pages=n),
        _in_query("maxPages"),
        whole(1),
    ),
    "max_tags": (
        lambda n: lambda db: db.extract(PAGE, max_tags=n),
        _in_query("maxTags"),
        whole(0),
    ),
    "tag_confidence": (
        lambda n: lambda db: db.extract(PAGE, tag_confidence=n),
        _in_query("tagConfidence"),
        lambda n: 0 <= n <= 1,
    ),
    "hops": (
        lambda n: lambda db: db.crawl(PAGE, hops=n),
        _in_query("maxHops"),
        whole(0, math.inf, -1),
    ),
    "max_to_crawl": (
        lambda n: lambda db: db.crawl(PAGE, max_to_crawl=n),
        _in_query("maxToCrawl"),
        whole(0),
    ),
    "crawl_delay": (
        lambda n: lambda db: db.crawl(PAGE, crawl_delay=n),
        lambda request: (
            _in_query("crawlDelay")(request) or -1
        ),  # -1 means "server default"
        lambda n: n >= 0 or n == -1,
    ),
    "poll_interval": (
        lambda n: lambda db: db.crawl(PAGE, poll_interval=n),
        None,
        lambda n: n >= 0,
    ),
    "num": (
        lambda n: lambda db: db.crawl_download("job", format="csv", num=n),
        _in_query("num"),
        whole(1),
    ),
    "max_number_of_sentences": (
        lambda n: lambda db: db.nlp("t", custom_summary={"max_number_of_sentences": n}),
        lambda request: json.loads(request.content)[0]["customSummary"][
            "maxNumberOfSentences"
        ],
        whole(1, 10),
    ),
}
# Small numbers, so that every bound and one step past it come up, and any other number.
small_numbers = st.integers(-6, 12) | st.sampled_from(
    [-0.5, 0.5, 0.25, 1.5, 0.0, 1.0, -1.0, 9.99]
)
sane_numbers = (
    small_numbers
    | st.integers(-(10**6), 10**6)
    | st.floats(-1e6, 1e6, allow_subnormal=False)
)
SPECIAL_FLOATS = [math.nan, math.inf, -math.inf]


@pytest.mark.parametrize("parameter", sorted(NUMBERS))
@given(flavor=flavors, number=sane_numbers)
@example(flavor="sync", number=-5)
@example(flavor="async", number=1.5)
@example(flavor="sync", number=0)
@example(flavor="async", number=0)
def test_law_08_a_number_is_used_unchanged_or_rejected(flavor, parameter, number):
    """For every numeric parameter with a documented range, an in-range value is used
    unchanged and an out-of-range value is rejected locally. None is dropped or clamped.

    Authority: LAW-08, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-08;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover booleans or numeric strings.
    """
    make, read, in_range = NUMBERS[parameter]
    server = Recorder(CONFIRMED)
    result = outcome(run, flavor, server, make(number))
    if in_range(number):
        assert not isinstance(result, Exception)
        (request,) = server.requests
        assert read is None or float(read(request)) == number
    else:
        assert isinstance(result, ValidationError)
        assert server.requests == []


@pytest.mark.parametrize("parameter", [*sorted(NUMBERS), "extra", "client timeout"])
@given(flavor=flavors, number=st.sampled_from(SPECIAL_FLOATS))
def test_law_08_nan_and_the_infinities_are_rejected(flavor, parameter, number):
    """For every numeric parameter, NaN and the infinities are rejected locally.

    Authority: LAW-08, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-08;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: a timeout of ``None`` is a documented value and is not covered here.
    """
    server = Recorder(CONFIRMED)
    options = {"timeout": number} if parameter == "client timeout" else {}
    extra = {"view": [number]} if parameter == "extra" else None
    make = (
        NUMBERS[parameter][0]
        if parameter in NUMBERS
        else lambda _: lambda db: db.dql("q", extra=extra)
    )
    assert isinstance(
        outcome(run, flavor, server, make(number), **options), ValidationError
    )
    assert server.requests == []


@given(
    field=st.sampled_from(["max_attempts", "base_delay", "max_delay"]),
    number=sane_numbers | st.sampled_from(SPECIAL_FLOATS),
)
def test_law_08_retry_settings_are_bounded(field, number):
    """For every retry setting, a value in range is kept and any other value is rejected. At
    least one attempt is made, and a delay is finite and not negative.

    Authority: LAW-08, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-08;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover settings changed after the policy was created.
    """
    in_range = whole(1) if field == "max_attempts" else lambda n: n >= 0
    policy = outcome(RetryPolicy, **{field: number})
    if math.isfinite(number) and in_range(number):
        assert getattr(policy, field) == number
    else:
        assert isinstance(policy, ValidationError)


@given(flavor=flavors, number=sane_numbers)
def test_law_08_the_client_timeout_is_bounded(flavor, number):
    """For every client timeout, a positive number of seconds is used unchanged and any other
    number is rejected locally.

    Authority: LAW-08, diffbot/diffbot-dev-docs docs/conventions/sdk-integration-laws.md#law-08;
    Andrew Wessels (@shixish), 2026-12-24
    Limits: does not cover ``None`` or ``httpx.Timeout`` objects.
    """
    server = Recorder(b'{"hits": 0}')
    result = outcome(run, flavor, server, lambda db: db.dql("q"), timeout=number)
    if number > 0:
        assert result == {"hits": 0}
        assert set(server.requests[0].extensions["timeout"].values()) == {number}
    else:
        assert isinstance(result, ValidationError)
        assert server.requests == []
