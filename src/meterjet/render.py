"""Deterministic invoice renderers: CSV, JSON, and a rich table."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

from rich import box
from rich.table import Table

from .models import Invoice

CSV_COLUMNS = ("meter", "quantity", "amount", "currency")


def format_quantity(quantity: Decimal) -> str:
    """Render a quantity without trailing zeros (e.g. ``1150.0`` -> ``1150``)."""
    text = str(quantity)
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def format_amount(amount: Decimal) -> str:
    """Render a money amount with exactly two decimal places."""
    return f"{amount:.2f}"


def write_csv(invoice: Invoice, path: str | Path) -> None:
    """Write the invoice as CSV with a fixed column order and a TOTAL row."""
    with Path(path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(CSV_COLUMNS)
        for line in invoice.lines:
            writer.writerow(
                [
                    line.meter,
                    format_quantity(line.quantity),
                    format_amount(line.amount),
                    invoice.currency,
                ]
            )
        writer.writerow(["TOTAL", "", format_amount(invoice.total), invoice.currency])


def invoice_to_dict(invoice: Invoice) -> dict[str, object]:
    """Convert an invoice to a JSON-serializable dict with stable string values."""
    return {
        "currency": invoice.currency,
        "total": format_amount(invoice.total),
        "lines": [
            {
                "meter": line.meter,
                "quantity": format_quantity(line.quantity),
                "amount": format_amount(line.amount),
            }
            for line in invoice.lines
        ],
    }


def write_json(invoice: Invoice, path: str | Path) -> None:
    """Write the invoice as pretty-printed JSON with sorted keys and no timestamps."""
    text = json.dumps(invoice_to_dict(invoice), indent=2, sort_keys=True) + "\n"
    Path(path).write_text(text, encoding="utf-8")


def build_table(invoice: Invoice) -> Table:
    """Build the rich table shown in the terminal for an invoice."""
    table = Table(title="MeterJet Invoice", box=box.ROUNDED)
    table.add_column("Meter", no_wrap=True)
    table.add_column("Quantity", justify="right")
    table.add_column("Amount", justify="right")
    table.add_column("Currency")
    for line in invoice.lines:
        table.add_row(
            line.meter, format_quantity(line.quantity), format_amount(line.amount), invoice.currency
        )
    table.add_row("TOTAL", "", format_amount(invoice.total), invoice.currency, style="bold")
    return table
