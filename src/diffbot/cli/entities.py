"""CLI command: db entities — identify and resolve entities in text via the Diffbot NLP API."""

import json
import sys

import click
from rich.console import Console
from rich.markup import escape
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.table import Table

from diffbot import AuthError, APIError
from diffbot.dql import quote

from ._common import get_client, number, rows, text as as_text

console = Console()

_PALETTE = [
    "cyan", "magenta", "yellow", "green", "blue", "red",
    "bright_cyan", "bright_magenta", "bright_yellow", "bright_green",
]


def _entity_id(entity: dict) -> str:
    """The Diffbot ID at the end of the entity's URI, or ``""``."""
    uri = as_text(entity.get("id") or entity.get("diffbotUri"))
    return uri.rstrip("/").rsplit("/", 1)[-1]


def _sentiment_label(score) -> str:
    score = number(score)
    if score is None:
        return ""
    if score > 0.1:
        return f"[green]+{score:.2f}[/green]"
    if score < -0.1:
        return f"[red]{score:.2f}[/red]"
    return f"[dim]{score:.2f}[/dim]"


def _highlight_mentions(text: str, ents: list, palette: list) -> str:
    spans = []
    for i, e in enumerate(ents):
        color = palette[i % len(palette)]
        mentions = e.get("mentions")
        for m in mentions if isinstance(mentions, list) else []:
            begin = m.get("beginOffset") if isinstance(m, dict) else None
            end = m.get("endOffset") if isinstance(m, dict) else None
            if isinstance(begin, int) and isinstance(end, int):
                spans.append((begin, end, color))

    if not spans:
        return escape(text)

    spans.sort(key=lambda s: s[0])

    parts = []
    pos = 0
    for begin, end, color in spans:
        if begin < pos:
            continue  # skip overlapping spans
        parts.append(escape(text[pos:begin]))
        parts.append(f"[bold underline {color}]{escape(text[begin:end])}[/bold underline {color}]")
        pos = end
    parts.append(escape(text[pos:]))
    return "".join(parts)


@click.command(name="entities")
@click.argument("text", required=False)
@click.option("-f", "--format", "fmt", type=click.Choice(["table", "json", "dql"]), default="table",
              help="Output format: table (default), json (raw), dql (id:or(...) filter ready for db dql export)")
@click.option("--lang", default="auto", help="Language code (default: auto)")
def entities(text, fmt, lang):
    """Identify and resolve entities and sentiment in text using the Diffbot NLP API.

    TEXT can be passed as an argument or piped via stdin.

    Entity IDs returned can be used in DQL for fast lookups:

      db entities "..." -f dql | xargs db dql export
    """
    if text is None:
        if sys.stdin.isatty():
            raise click.UsageError("provide TEXT as an argument or pipe text via stdin")
        text = sys.stdin.read().strip()
        if not text:
            raise click.UsageError("no text provided")

    db = get_client()
    try:
        is_interactive = sys.stdout.isatty()
        if is_interactive:
            with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"), transient=True) as progress:
                progress.add_task(description="Resolving entities...", total=None)
                result = db.entities(text, lang=lang)
        else:
            result = db.entities(text, lang=lang)

        if fmt == "json":
            sys.stdout.write(json.dumps(result, indent=2))
            sys.stdout.write("\n")
            return

        ents = rows(result, "entities")

        if fmt == "dql":
            ids = [eid for eid in map(_entity_id, ents) if eid]
            if not ids:
                return
            sys.stdout.write("id:or(" + ",".join(quote(i, field="entity id") for i in ids) + ")\n")
            return

        doc_sentiment = result.get("sentiment")
        if doc_sentiment is not None:
            console.print(f"Document sentiment: {_sentiment_label(doc_sentiment)}")
            console.print()

        if not ents:
            console.print("[dim]No entities found.[/dim]")
            return

        table = Table(show_header=True, header_style="bold", show_lines=False)
        table.add_column("Entity", overflow="fold")
        table.add_column("Type", no_wrap=True)
        table.add_column("Confidence", no_wrap=True, justify="right")
        table.add_column("Salience", no_wrap=True, justify="right")
        table.add_column("Sentiment", no_wrap=True, justify="right")
        table.add_column("Diffbot ID", overflow="fold", style="dim")

        for i, e in enumerate(ents):
            color = _PALETTE[i % len(_PALETTE)]
            name = escape(as_text(e.get("name") or e.get("label")))
            all_types = e.get("allTypes")
            first_type = all_types[0] if isinstance(all_types, list) and all_types else None
            etype = first_type.get("name") if isinstance(first_type, dict) else e.get("type")
            confidence = number(e.get("confidence"))
            salience = number(e.get("salience"))
            sentiment = e.get("sentiment")
            eid = _entity_id(e)
            conf_str = f"{confidence:.2f}" if confidence is not None else ""
            sal_str = f"{salience:.2f}" if salience is not None else ""
            table.add_row(
                f"[{color}]● {name}[/{color}]",
                escape(as_text(etype)), conf_str, sal_str, _sentiment_label(sentiment), escape(eid),
            )

        console.print(_highlight_mentions(text, ents, _PALETTE))
        console.print()
        console.print(table)
        console.print(f"[dim]{len(ents)} entit{'y' if len(ents) == 1 else 'ies'} found[/dim]")

    except AuthError:
        click.echo("Error: Invalid or unauthorized API token.", err=True)
        raise click.Abort()
    except APIError as e:
        click.echo(f"API error {e.status_code}: {e._detail}", err=True)
        raise click.Abort()
