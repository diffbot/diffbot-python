import sys

import pytest

from diffbot import Diffbot, resolve_token

# The law tests need Hypothesis, whose current releases don't support Python 3.9 and 3.10.
collect_ignore_glob = [] if sys.version_info >= (3, 11) else ["test_laws_*.py"]


@pytest.fixture(scope="session")
def live_token():
    token = resolve_token()
    if not token:
        pytest.skip("no Diffbot token found (set DIFFBOT_API_TOKEN or ~/.diffbot/credentials)")
    return token


@pytest.fixture(scope="session")
def db(live_token):
    return Diffbot(token=live_token)
