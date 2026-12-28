"""Shared Diffbot credential resolution for both the library and the CLI.

The same lookup chain is used everywhere so a single credential works for the
``db`` CLI and any Python script that constructs a client:

1. An explicit token passed to the client / function.
2. The ``DIFFBOT_API_TOKEN`` environment variable.
3. A ``DIFFBOT_API_TOKEN=...`` line in ``~/.diffbot/credentials``.

A blank value counts as unset at every step, and so does a credentials file that is
missing, unreadable or not valid UTF-8.
"""

import os
import pathlib
import unicodedata
from typing import Any, Optional

from .errors import ValidationError

TOKEN_ENV_VAR = "DIFFBOT_API_TOKEN"
# ``expanduser`` leaves "~" alone when there is no home directory; ``Path.home()`` raises.
CREDENTIALS_PATH = pathlib.Path(os.path.expanduser("~")) / ".diffbot" / "credentials"


def _read_credentials_file() -> str:
    try:
        text = CREDENTIALS_PATH.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith(f"{TOKEN_ENV_VAR}="):
            return line[len(TOKEN_ENV_VAR) + 1:].strip()
    return ""


def resolve_token(token: Optional[str] = None) -> str:
    """Resolve a Diffbot API token from the explicit argument, env var, or file.

    Returns an empty string if no token can be found.
    """
    if token and token.strip():
        return token.strip()

    env_token = os.environ.get(TOKEN_ENV_VAR, "").strip()
    if env_token:
        return env_token

    return _read_credentials_file()


def require_token(token: Any) -> str:
    """Return ``token`` trimmed, or raise :class:`ValidationError` (which never shows the
    value) if it is blank or can't be sent."""
    if not isinstance(token, str) or not token.strip():
        raise ValidationError("token is required")
    token = token.strip()
    # Cc: control characters. Cs: lone surrogates, which can't be encoded.
    if any(unicodedata.category(char) in ("Cc", "Cs") for char in token):
        raise ValidationError("token contains a control or unencodable character")
    return token
