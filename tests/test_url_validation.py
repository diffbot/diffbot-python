import httpx
import pytest
from click.testing import CliRunner

from diffbot import Diffbot, DiffbotAsync, ValidationError, normalize_web_url, validate_extract_url
from diffbot.cli import main


@pytest.mark.parametrize(
    "url,expected",
    [
        ("example.com", "https://example.com"),
        ("  example.com/a?b=c#d  ", "https://example.com/a?b=c#d"),
        ("example.com:8080/path", "https://example.com:8080/path"),
        ("//example.com/x", "https://example.com/x"),
        ("http://example.com", "http://example.com"),
        ("HTTPS://Example.COM/Path", "https://Example.COM/Path"),
        ("httpbin.org/get", "https://httpbin.org/get"),
        ("https://example.com./", "https://example.com./"),
        ("https://bücher.example/", "https://bücher.example/"),
        ("https://example.com/a%20b?q=c%20d", "https://example.com/a%20b?q=c%20d"),
        ("https://example.com/@user?e=a@b.com", "https://example.com/@user?e=a@b.com"),
        ("https://8.8.8.8/", "https://8.8.8.8/"),
        ("https://[2606:4700:4700::1111]:443/", "https://[2606:4700:4700::1111]:443/"),
        ("https://[::ffff:8.8.8.8]/", "https://[::ffff:8.8.8.8]/"),
        ("https://local.example.com", "https://local.example.com"),
        ("https://internal.com", "https://internal.com"),
        ("https://123.example.com", "https://123.example.com"),
        # a leading zero means octal: this is 8.0.0.1
        ("https://010.0.0.1", "https://010.0.0.1"),
    ],
)
def test_public_urls_pass(url, expected):
    assert validate_extract_url(url) == expected
    assert normalize_web_url(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "",
        "   ",
        "ftp://example.com",
        "file:///etc/passwd",
        "file:/etc/passwd",
        "gopher://example.com",
        "javascript:alert(1)",
        "data:text/html,hi",
        "mailto:a@example.com",
        "https://",
        "https:///path",
        "http:////127.0.0.1",
        "https://user@example.com",
        "https://user:pass@example.com",
        "https://@example.com",
        "http://example.com\\@127.0.0.1/",
        "http://127.0.0.1\\.example.com/",
        "http://exa mple.com",
        "https://example.com/a b",
        "https://example.com/\u00a0x",
        "\x1chttps://example.com",
        "http://example.com:" + "9" * 5000,
        "http://1_0.0.0.1",
        "http://exa\nmple.com",
        "http://127.0.0.1\t.example.com",
        "http://%31%32%37.0.0.1/",
        "http://example..com",
        "http://example.com:99999",
        "http://example.com:abc",
        "http://[::1",
        "http://[::1]evil.com",
        "http://[example.com]",
        "http://[fe80::1%25eth0]/",
        "http://256.256.256.256",
        "http://1.2.3.4.5",
        "http://4294967296",
        "http://09.1.1.1",
        "http://foo.123",
        "http://" + "a" * 64 + ".com",
    ],
)
@pytest.mark.parametrize("validator", [normalize_web_url, validate_extract_url])
def test_malformed_and_unsafe_urls_rejected_even_without_ip_blocking(validator, url):
    with pytest.raises(ValidationError):
        validator(url)


@pytest.mark.parametrize(
    "host",
    [
        # loopback, private, link-local, reserved, unspecified, multicast, CGNAT
        "127.0.0.1",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.1.1",
        "0.0.0.0",
        "224.0.0.1",
        "240.0.0.1",
        "255.255.255.255",
        "100.64.0.1",
        # metadata addresses
        "169.254.169.254",
        "100.100.100.200",
        "192.0.0.192",
        "168.63.129.16",
        # shorthand, integer, hex and octal forms
        "127.1",
        "127.0.1",
        "2130706433",
        "0x7f000001",
        "0X7F000001",
        "0x7f.0.0.1",
        "017700000001",
        "0177.0.0.1",
        "2852039166",
        "0",
        "127.0.0.1.",
        # disguised with Unicode or invisible characters
        "１２７.０.０.１",
        "127。0。0。1",
        "①②⑦.0.0.1",
        "\U0001fbf1\U0001fbf2\U0001fbf7.0.0.1",  # segmented digits
        "local\U000e0100host",  # variation selector
        "local­host",
        "ｌｏｃａｌｈｏｓｔ",
        # IPv6
        "[::1]",
        "[::]",
        "[fe80::1]",
        "[fc00::1]",
        "[fd00:ec2::254]",
        "[fec0::1]",
        "[ff02::1]",
        "[::ffff:127.0.0.1]",
        "[::ffff:7f00:1]",
        "[0:0:0:0:0:ffff:169.254.169.254]",
        "[::ffff:10.0.0.1]",
        "[64:ff9b::7f00:1]",
        "[2002:7f00:1::]",
        "[::127.0.0.1]",
        # names
        "localhost",
        "LOCALHOST",
        "localhost.",
        "api.localhost",
        "printer.local",
        "db.internal",
        "router.home.arpa",
        "metadata",
        "metadata.google.internal",
        "Metadata.Google.Internal.",
        "metadata.goog",
        "instance-data",
        "instance-data.ec2.internal",
    ],
)
def test_private_hosts_blocked_unless_allowed(host):
    url = f"http://{host}/latest"
    with pytest.raises(ValidationError, match="allow_private_urls"):
        validate_extract_url(url)
    assert validate_extract_url(url, allow_private_urls=True) == url
    assert normalize_web_url(url) == url


def test_errors_are_value_errors_and_do_not_echo_the_url():
    with pytest.raises(ValueError) as exc_info:
        validate_extract_url("https://user:hunter2@example.com/?token=abc")
    assert "hunter2" not in str(exc_info.value)
    assert "abc" not in str(exc_info.value)


@pytest.mark.parametrize("value", [None, 1, b"example.com"])
def test_non_string_rejected(value):
    with pytest.raises(ValidationError):
        validate_extract_url(value)


def _handler(seen):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"objects": []})

    return handler


def test_extract_blocks_private_urls_before_sending():
    seen: list = []
    with Diffbot(token="test-token", transport=httpx.MockTransport(_handler(seen))) as db:
        with pytest.raises(ValidationError):
            db.extract("http://169.254.169.254/latest/meta-data")
        with pytest.raises(ValidationError):
            db.extract("127.1", "article", allow_private_urls=False)
    assert seen == []


def test_extract_opt_out_is_not_sent_on_the_wire():
    seen: list = []
    with Diffbot(token="test-token", transport=httpx.MockTransport(_handler(seen))) as db:
        db.extract("http://localhost:3000/page", allow_private_urls=True)
    assert seen[0].url.params["url"] == "http://localhost:3000/page"
    assert "allow_private_urls" not in seen[0].url.params


@pytest.mark.anyio
async def test_async_extract_validates_and_opts_out():
    seen: list = []
    async with DiffbotAsync(token="test-token", transport=httpx.MockTransport(_handler(seen))) as db:
        with pytest.raises(ValidationError):
            await db.extract("http://[::ffff:127.0.0.1]/")
        assert seen == []
        await db.extract("10.0.0.1", allow_private_urls=True)
    assert seen[0].url.params["url"] == "https://10.0.0.1"
    assert "allow_private_urls" not in seen[0].url.params


def test_cli_extract_reports_a_blocked_url_without_a_traceback(monkeypatch):
    monkeypatch.setenv("DIFFBOT_API_TOKEN", "test-token")
    result = CliRunner().invoke(main, ["extract", "http://127.0.0.1"])
    assert result.exit_code == 1
    assert "Error: URL points to a private" in result.output
