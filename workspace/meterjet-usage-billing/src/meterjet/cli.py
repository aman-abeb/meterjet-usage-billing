"""Command line interface for MeterJet."""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

from .engine import build_invoice, load_events, load_rules
from .render import build_table, write_csv, write_json

app = typer.Typer(
    name="meterjet",
    help="Offline deterministic usage-based billing engine: JSONL events in, tiered invoice line items out.",
    no_args_is_help=True,
)


@app.callback()
def main() -> None:
    """MeterJet: offline deterministic usage-based billing."""


@app.command()
def invoice(
    events: Path = typer.Option(
        ..., "--events", help="JSONL file with usage events.", exists=True, dir_okay=False
    ),
    rules: Path = typer.Option(
        ..., "--rules", help="JSON file with pricing rules.", exists=True, dir_okay=False
    ),
    out: Path = typer.Option(
        ..., "--out", help="Invoice output file (.csv or .json).", dir_okay=False
    ),
    output_format: str | None = typer.Option(
        None,
        "--format",
        help="Output format: 'csv' or 'json' (inferred from --out suffix when omitted).",
    ),
) -> None:
    """Build a deterministic invoice from usage events and pricing rules."""
    fmt = (output_format or ("json" if out.suffix.lower() == ".json" else "csv")).lower()
    if fmt not in {"csv", "json"}:
        raise typer.BadParameter(f"unsupported format {output_format!r}: expected 'csv' or 'json'")
    console = Console()
    try:
        catalog = load_rules(rules)
        result = build_invoice(load_events(events), catalog)
    except ValueError as exc:
        console.print(f"[red]error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    if fmt == "json":
        write_json(result, out)
    else:
        write_csv(result, out)
    console.print(build_table(result))
    console.print(f"Invoice written to {out} ({fmt})")
