"""Validation for web URLs handed to Diffbot, including SSRF-style host blocking.

The checks look only at the URL text. No DNS lookup is made, so a public name that
resolves (or redirects) to a private address is not detected.
"""

import ipaddress
import re
import socket
from typing import Union
from urllib.parse import urlsplit

from .errors import ValidationError

_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
# A colon not followed by a port number is a scheme without "//" (file:/x, mailto:a@b).
_BARE_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:(?![0-9]+(?:[/?#]|$))")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
# host[:port] or [ipv6][:port]; anything else in the authority is malformed.
_AUTHORITY_RE = re.compile(r"(?:\[(?P<ipv6>[0-9A-Fa-f:.]+)\]|(?P<name>[^:\[\]]+))(?::(?P<port>[0-9]*))?")
_HOSTNAME_RE = re.compile(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)*")
# A final label like this makes browsers and libc read the whole host as an IPv4 address.
_NUMERIC_LABEL_RE = re.compile(r"[0-9]+|0x[0-9a-f]*")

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

# Ranges that ``is_global`` misses on some supported Python versions, or that are
# publicly numbered but reach cloud infrastructure.
_BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(net)
    for net in (
        "100.64.0.0/10",  # carrier-grade NAT, includes Alibaba's metadata address
        "192.0.0.0/24",  # IETF protocol assignments, includes Oracle's metadata address
        "168.63.129.16/32",  # Azure platform endpoint
        "fec0::/10",  # deprecated site-local
        "2002::/16",  # 6to4, can tunnel to private IPv4
    )
)
_NAT64 = ipaddress.ip_network("64:ff9b::/96")

_IPAddress = Union[ipaddress.IPv4Address, ipaddress.IPv6Address]


class URLValidationError(ValidationError, ValueError):
    """A URL was rejected. Both a :class:`~diffbot.ValidationError` and a ``ValueError``."""


def _is_blocked_ip(ip: _IPAddress) -> bool:
    if isinstance(ip, ipaddress.IPv6Address):
        # Judge an embedded IPv4 address as that address.
        if ip.ipv4_mapped is not None:
            return _is_blocked_ip(ip.ipv4_mapped)
        if ip in _NAT64:
            return _is_blocked_ip(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    return (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or any(ip in net for net in _BLOCKED_NETWORKS)
    )


def _check_name(name: str, allow_private_urls: bool) -> None:
    """Validate a non-IPv6 host, and block it if it is private."""
    try:
        # Folds full-width characters, ideographic dots and invisible characters the way
        # a fetcher would, so they can't disguise a blocked host.
        host = name.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise URLValidationError("URL has an invalid host") from None
    if host.endswith("."):
        host = host[:-1]
    if not _HOSTNAME_RE.fullmatch(host):
        raise URLValidationError("URL has an invalid host")

    labels = host.split(".")
    if _NUMERIC_LABEL_RE.fullmatch(labels[-1]):
        # inet_aton also reads the shorthand forms: 127.1, 2130706433, 0x7f000001.
        try:
            ip = ipaddress.IPv4Address(socket.inet_aton(host))
        except OSError:
            raise URLValidationError("URL has an invalid IP address") from None
        # A leading zero means octal to some parsers and decimal to others.
        ambiguous = any(len(p) > 1 and p[0] == "0" and p[1] != "x" for p in labels)
        blocked = ambiguous or _is_blocked_ip(ip)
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
    url = url.strip()
    if not url:
        raise URLValidationError("URL is required")
    if _CONTROL_RE.search(url):
        raise URLValidationError("URL must not contain control characters")
    if url.startswith("//"):
        url = f"https:{url}"
    elif not _SCHEME_RE.match(url):
        if _BARE_SCHEME_RE.match(url):
            raise URLValidationError("only http and https URLs are supported")
        url = f"https://{url}"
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
    if port and int(port) > 65535:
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
    http(s) URL with a valid host and no embedded credentials.

    Private hosts are allowed; use :func:`validate_extract_url` to block them. The
    rest of the URL is returned as written. Raises :class:`URLValidationError` (a
    :class:`~diffbot.ValidationError` and ``ValueError``).
    """
    return _check(url, allow_private_urls=True)


def validate_extract_url(url: str, *, allow_private_urls: bool = False) -> str:
    """:func:`normalize_web_url`, plus reject private, loopback, link-local, reserved and
    cloud-metadata hosts unless ``allow_private_urls=True``.

    IP addresses are recognised in shorthand, integer, hex and IPv4-mapped IPv6 forms.
    ``localhost``, ``.local``, ``.internal`` and metadata hostnames are blocked too.
    No DNS lookup is made, so this does not catch a public name that resolves or
    redirects to a private address.
    """
    return _check(url, allow_private_urls=allow_private_urls)
