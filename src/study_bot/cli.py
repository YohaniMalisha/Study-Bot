"""Typer CLI: `study-bot ingest | list | delete | ask | usage`."""

import logging
from pathlib import Path
from typing import Annotated

import typer

from study_bot.container import Container
from study_bot.llm.base import LLMError
from study_bot.models import DocType
from study_bot.retrieval.retriever import SearchFilters

app = typer.Typer(help="Study Bot: a local-first RAG study assistant.", no_args_is_help=True)

_STATUS_COLOURS = {"added": "green", "replaced": "cyan", "skipped": "white", "failed": "red"}


@app.callback()
def main(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
    """Configure logging."""
    logging.basicConfig(
        level=logging.INFO if verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )


@app.command()
def ingest(
    path: Annotated[Path, typer.Argument(exists=True, help="File or folder (recursive)")],
    module: Annotated[str | None, typer.Option(help="Module slug, e.g. deep-learning")] = None,
    week: Annotated[int | None, typer.Option(help="Week number")] = None,
    doc_type: Annotated[DocType | None, typer.Option("--type", help="Document type")] = None,
) -> None:
    """Ingest documents locally (no API usage)."""
    typer.echo("Loading embedding model...")
    typer.echo("Recordings are transcribed locally (only once); this can take a few minutes each.")
    results = Container().pipeline.ingest_path(path, module=module, week=week, doc_type=doc_type)
    if not results:
        typer.echo("No supported files found.")
        raise typer.Exit(1)
    for r in results:
        line = f"{r.status:>8}  {r.source_file}"
        line += f"  ({r.chunks} chunks)" if r.status != "failed" else f"  {r.error}"
        typer.secho(line, fg=_STATUS_COLOURS.get(r.status))
    counts = {s: sum(r.status == s for r in results) for s in _STATUS_COLOURS}
    typer.echo(", ".join(f"{n} {s}" for s, n in counts.items() if n))
    if counts["failed"]:
        raise typer.Exit(1)


@app.command("list")
def list_documents(module: Annotated[str | None, typer.Option(help="Module slug")] = None) -> None:
    """List ingested documents."""
    docs = Container().registry.list_documents(module)
    if not docs:
        typer.echo("No documents ingested yet.")
        return
    for d in docs:
        week = f"w{d.week:02d}" if d.week is not None else "  - "
        typer.echo(
            f"{d.doc_id}  {d.module:<20} {week}  {d.doc_type:<10} {d.chunk_count:>4}  "
            f"{d.source_file}"
        )


@app.command()
def delete(doc_id: str) -> None:
    """Delete a document and its chunks."""
    if Container().pipeline.delete(doc_id):
        typer.echo(f"Deleted {doc_id}")
    else:
        typer.secho(f"No document with id {doc_id}", fg="red")
        raise typer.Exit(1)


@app.command()
def ask(
    question: str,
    module: Annotated[str | None, typer.Option(help="Restrict to a module")] = None,
    week: Annotated[int | None, typer.Option(help="Restrict to a week")] = None,
    web: Annotated[bool, typer.Option("--web", help="Add Wikipedia and paper sources")] = False,
) -> None:
    """Ask a question and get a cited answer."""
    container = Container()
    try:
        answer = container.qa.ask(
            question, SearchFilters(module=module, week=week), include_web=web
        )
    except LLMError as exc:
        typer.secho(str(exc), fg="red")
        raise typer.Exit(1) from exc
    typer.echo(f"\n{answer.text}\n")
    if answer.sources:
        typer.secho("Sources", bold=True)
        for s in answer.sources:
            marker = "*" if s.cited else " "
            location = f", {s.location_label}" if s.location_label else ""
            typer.echo(f" {marker}[{s.number}] {s.source_file}{location}  (score {s.score:.2f})")
    for w in answer.web_sources:
        marker = "*" if w.cited else " "
        typer.echo(f" {marker}[W{w.number}] {w.source.title} ({w.source.provider})  {w.source.url}")
    if answer.sources or answer.web_sources:
        typer.echo(" (* = cited in the answer)")


@app.command()
def usage(
    today: Annotated[bool, typer.Option("--today", help="Only today's totals")] = False,
    days: Annotated[int, typer.Option(help="Days of history")] = 7,
) -> None:
    """Show Gemini API usage."""
    container = Container()
    summary = container.registry.usage_today()
    limit = container.settings.llm_daily_request_warning
    typer.echo(
        f"Today: {summary.requests} requests ({summary.rate_limited} rate-limited), "
        f"{summary.input_tokens} input / {summary.output_tokens} output tokens"
    )
    if summary.requests >= limit:
        typer.secho(f"Warning: past the daily warning level of {limit} requests.", fg="yellow")
    if today:
        return
    rows = container.registry.usage_by_day(days)
    if rows:
        typer.echo(f"\nLast {days} days:")
        for r in rows:
            typer.echo(f"  {r['day']}  {r['model']:<28} {r['requests']:>5} requests")


if __name__ == "__main__":
    app()
