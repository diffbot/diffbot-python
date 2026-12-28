import pathlib
from typing import Any, Dict, List, Optional

import click
import httpx

from diffbot import Diffbot, DiffbotError, InvalidResponseError, resolve_token
from diffbot._auth import CREDENTIALS_PATH, TOKEN_ENV_VAR


class DiffbotGroup(click.Group):
    """Reports SDK and network errors that a command doesn't handle itself as a one-line
    message instead of a traceback."""

    def invoke(self, ctx: click.Context) -> Any:
        try:
            return super().invoke(ctx)
        except (DiffbotError, httpx.HTTPError) as exc:
            raise click.ClickException(str(exc) or type(exc).__name__)


# The API can leave out, null or mistype any field, so output code reads fields with these.


def rows(data: Any, key: str) -> List[Dict[str, Any]]:
    """The list of objects ``data[key]``. Raises if it is missing, which is a failure and
    not an empty result."""
    value = data.get(key) if isinstance(data, dict) else None
    if not isinstance(value, list) or not all(isinstance(row, dict) for row in value):
        raise InvalidResponseError(200, "", f"the response has no valid {key!r} list")
    return value


def text(value: Any, default: str = "") -> str:
    return default if value is None else str(value)


def number(value: Any) -> Optional[float]:
    return value if isinstance(value, (int, float)) else None


def get_client() -> Diffbot:
    """Build a Diffbot client using the shared credential resolution chain.

    Looks at the DIFFBOT_API_TOKEN env var, then ~/.diffbot/credentials.
    """
    token = resolve_token()
    if not token:
        click.echo(
            "Error: no Diffbot API token found.\n"
            f"  Set a {TOKEN_ENV_VAR} environment variable, or\n"
            f"  write '{TOKEN_ENV_VAR}=YOUR_TOKEN' to {CREDENTIALS_PATH}",
            err=True,
        )
        raise click.Abort()
    return Diffbot(token=token)


def write_output(path: str, text: str) -> None:
    """Write text to path, creating missing parent folders."""
    dest = pathlib.Path(path).expanduser()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text)
