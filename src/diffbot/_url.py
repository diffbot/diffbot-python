"""Validation for web URLs handed to Diffbot, including SSRF-style host blocking.

The checks look only at the URL text. No DNS lookup is made, so a public name that
resolves (or redirects) to a private address is not detected.
"""

import ipaddress
import re
import unicodedata
from typing import Optional, Union
from urllib.parse import urlsplit

from .errors import ValidationError

_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
# A colon not followed by a port number is a scheme without "//" (file:/x, mailto:a@b).
_BARE_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:(?![0-9]+(?:[/?#]|$))")
# Outer whitespace to trim. ``str.strip()`` would also hide the control characters
# U+001C-U+001F and U+0085, which must be rejected.
_OUTER_SPACE_RE = re.compile(r"^[^\S\x1c-\x1f\x85]+|[^\S\x1c-\x1f\x85]+\Z")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
# host[:port] or [ipv6][:port]; anything else in the authority is malformed.
_AUTHORITY_RE = re.compile(r"(?:\[(?P<ipv6>[0-9A-Fa-f:.]+)\]|(?P<name>[^:\[\]]+))(?::(?P<port>[0-9]*))?")
_HOSTNAME_RE = re.compile(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*")
# A final label like this makes browsers and libc read the whole host as an IPv4 address.
_NUMERIC_LABEL_RE = re.compile(r"[0-9]+|0x[0-9a-f]*")
# Characters URL parsers drop from a host name.
_VARIATION_SELECTOR_RE = re.compile(r"[\u034f\u180b-\u180f\ufe00-\ufe0f\U000e0100-\U000e01ef]")

_BLOCKED_HOSTS = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        # Cloud metadata services (*.internal names are covered by the suffix rule).
        "metadata",
        "metadata.goog",
        "instance-data",
        "metadata.tencentyun.com",
        "metadata.packet.net",
        "metadata.platformequinix.com",
    }
)
_BLOCKED_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")

# Listed explicitly because ``ipaddress`` properties such as ``is_global`` differ between
# Python versions and miss some of these ranges.
_BLOCKED_IPV4 = tuple(
    ipaddress.IPv4Network(net)
    for net in (
        "0.0.0.0/8",  # unspecified, "this network"
        "10.0.0.0/8",  # private
        "100.64.0.0/10",  # shared (carrier-grade NAT), includes Alibaba's metadata address
        "127.0.0.0/8",  # loopback
        "168.63.129.16/32",  # Azure platform endpoint: only reachable inside Azure
        "169.254.0.0/16",  # link-local, includes the usual metadata address
        "172.16.0.0/12",  # private
        "192.0.0.0/24",  # IETF protocol assignments, includes Oracle's metadata address
        "192.0.2.0/24",  # documentation
        "192.168.0.0/16",  # private
        "198.18.0.0/15",  # benchmarking
        "198.51.100.0/24",  # documentation
        "203.0.113.0/24",  # documentation
        "224.0.0.0/4",  # multicast
        "240.0.0.0/4",  # reserved, includes broadcast
    )
)
#: The only IPv6 range assigned to public hosts. Loopback, unspecified, link-local,
#: site-local, unique-local, multicast and unassigned addresses are all outside it.
_GLOBAL_IPV6 = ipaddress.IPv6Network("2000::/3")
_BLOCKED_IPV6 = tuple(
    ipaddress.IPv6Network(net)
    for net in (
        "2001::/23",  # IETF protocol assignments, includes Teredo and benchmarking
        "2001:db8::/32",  # documentation
        "3fff::/20",  # documentation
    )
)
_NAT64 = ipaddress.IPv6Network("64:ff9b::/96")

_IPAddress = Union[ipaddress.IPv4Address, ipaddress.IPv6Address]


class URLValidationError(ValidationError, ValueError):
    """A URL was rejected. Both a :class:`~diffbot.ValidationError` and a ``ValueError``."""


def _is_blocked_ip(ip: _IPAddress) -> bool:
    if isinstance(ip, ipaddress.IPv4Address):
        return any(ip in net for net in _BLOCKED_IPV4)
    # Judge an embedded IPv4 address as that address.
    embedded = ip.ipv4_mapped or ip.sixtofour
    if embedded is None and ip in _NAT64:
        embedded = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    if embedded is not None:
        return _is_blocked_ip(embedded)
    return ip not in _GLOBAL_IPV6 or any(ip in net for net in _BLOCKED_IPV6)


def _parse_ipv4(host: str) -> Optional[ipaddress.IPv4Address]:
    """Parse ``host`` like the WHATWG URL Standard's IPv4 parser: one to four parts, each
    decimal, octal (``0177``) or hex (``0x7f``), the last one filling the remaining bytes."""
    values = []
    for part in host.split("."):
        if not _NUMERIC_LABEL_RE.fullmatch(part):
            return None
        try:
            if part.startswith("0x"):
                values.append(int(part[2:] or "0", 16))
            else:
                values.append(int(part, 8 if part.startswith("0") else 10))
        except ValueError:  # an octal part with an 8 or 9
            return None
    *leading, last = values
    if len(values) > 4 or any(value > 255 for value in leading) or last >= 256 ** (5 - len(values)):
        return None
    for index, value in enumerate(leading):
        last += value * 256 ** (3 - index)
    return ipaddress.IPv4Address(last)


def _to_ascii(name: str) -> str:
    """Fold full-width characters, ideographic dots and invisible characters the way a
    fetcher would, so they can't disguise a blocked host."""
    visible = "".join(char for char in name if unicodedata.category(char) != "Cf")
    folded = unicodedata.normalize("NFKC", _VARIATION_SELECTOR_RE.sub("", visible))
    return folded.encode("idna").decode("ascii").lower()


def _check_name(name: str, allow_private_urls: bool) -> None:
    """Validate a non-IPv6 host, and block it if it is private."""
    try:
        host = _to_ascii(name)
    except UnicodeError:
        raise URLValidationError("URL has an invalid host") from None
    if host.endswith("."):
        host = host[:-1]
    if not _HOSTNAME_RE.fullmatch(host):
        raise URLValidationError("URL has an invalid host")

    if _NUMERIC_LABEL_RE.fullmatch(host.rpartition(".")[2]):
        ip = _parse_ipv4(host)
        if ip is None:
            raise URLValidationError("URL has an invalid IP address")
        blocked = _is_blocked_ip(ip)
    else:
        blocked = host in _BLOCKED_HOSTS or host.endswith(_BLOCKED_SUFFIXES)
    if blocked and not allow_private_urls:
        raise _private_host_error()


def _private_host_error() -> URLValidationError:
    return URLValidationError(
        "URL points to a private, local, reserved or metadata address "
        "(pass allow_private_urls=True to allow it)"
    )


def _check(url: str, allow_private_urls: bool) -> str:
    # Error messages never include the URL: it may carry credentials or tokens.
    if not isinstance(url, str):
        raise URLValidationError("URL must be a string")
    url = _OUTER_SPACE_RE.sub("", url)
    if not url:
        raise URLValidationError("URL is required")
    if _CONTROL_RE.search(url):
        raise URLValidationError("URL must not contain control characters")
    if any(char.isspace() for char in url):
        raise URLValidationError("URL must not contain whitespace; percent-encode it")
    if url.startswith("//"):
        url = f"https:{url}"
    elif not _SCHEME_RE.match(url):
        if _BARE_SCHEME_RE.match(url):
            raise URLValidationError("only http and https URLs are supported")
        url = f"https://{url}"
    scheme, separator, rest = url.partition("://")
    url = scheme.lower() + separator + rest
    try:
        parts = urlsplit(url)
    except ValueError:
        raise URLValidationError("URL is malformed") from None
    if parts.scheme not in ("http", "https"):
        raise URLValidationError("only http and https URLs are supported")
    authority = parts.netloc
    if "@" in authority:
        raise URLValidationError("URL must not contain a username or password")
    match = _AUTHORITY_RE.fullmatch(authority)
    if not match:
        raise URLValidationError("URL has a missing or invalid host")
    port = match.group("port")
    port = (port or "").lstrip("0")
    if len(port) > 5 or int(port or 0) > 65535:
        raise URLValidationError("URL has an invalid port")

    ipv6 = match.group("ipv6")
    if ipv6 is None:
        _check_name(match.group("name"), allow_private_urls)
    else:
        try:
            ip = ipaddress.IPv6Address(ipv6)
        except ValueError:
            raise URLValidationError("URL has an invalid IP address") from None
        if not allow_private_urls and _is_blocked_ip(ip):
            raise _private_host_error()
    return url


def normalize_web_url(url: str) -> str:
    """Trim ``url``, default it to ``https://``, and check that it is a well-formed
    http(s) URL with a valid host, no embedded credentials and no whitespace.

    Private hosts are allowed; use :func:`validate_extract_url` to block them. The
    scheme is lower-cased and the rest of the URL is returned as written. Raises
    :class:`URLValidationError` (a :class:`~diffbot.ValidationError` and ``ValueError``).
    """
    return _check(url, allow_private_urls=True)


def validate_extract_url(url: str, *, allow_private_urls: bool = False) -> str:
    """:func:`normalize_web_url`, plus reject private, loopback, link-local, reserved and
    cloud-metadata hosts unless ``allow_private_urls=True``.

    IP addresses are recognised in shorthand, integer, hex, octal and IPv4-embedding IPv6
    forms (so ``010.0.0.1`` is the public address 8.0.0.1, as in a browser).
    ``localhost``, ``.local``, ``.internal`` and metadata hostnames are blocked too.
    No DNS lookup is made, so this does not catch a public name that resolves or
    redirects to a private address.
    """
    return _check(url, allow_private_urls=allow_private_urls)


def validate_seeds(seeds: str, *, allow_private_urls: bool = False) -> str:
    """Validate each whitespace-separated URL in ``seeds``; return them space-separated."""
    if not isinstance(seeds, str):
        raise URLValidationError("URL must be a string")
    # Not ``str.split()``: it would treat some control characters as separators.
    urls = [seed for seed in re.split(r"[ \t\r\n\v\f]+", seeds) if seed]
    if not urls:
        raise URLValidationError("URL is required")
    return " ".join(_check(url, allow_private_urls) for url in urls)
