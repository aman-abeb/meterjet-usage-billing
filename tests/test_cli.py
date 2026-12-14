"""End-to-end tests for the meterjet CLI."""

import json
from pathlib import Path

from typer.testing import CliRunner

from meterjet.cli import app

runner = CliRunner()
EXAMPLES = Path(__file__).resolve().parents[1] / "examples"

EXPECTED_CSV = (
    "meter,quantity,amount,currency\n"
    "api_calls,1750,13.75,USD\n"
    "storage_gb,150,12.50,USD\n"
    "TOTAL,,26.25,USD\n"
)


def run_invoice(out: Path, *extra: str):
    return runner.invoke(
        app,
        [
            "invoice",
            "--events",
            str(EXAMPLES / "sample.jsonl"),
            "--rules",
            str(EXAMPLES / "pricing.json"),
            "--out",
            str(out),
            *extra,
        ],
    )


def test_invoice_csv_end_to_end(tmp_path: Path) -> None:
    out = tmp_path / "invoice.csv"
    result = run_invoice(out)
    assert result.exit_code == 0, result.output
    assert out.read_text(encoding="utf-8") == EXPECTED_CSV
    assert "api_calls" in result.output
    assert "26.25" in result.output


def test_invoice_output_is_deterministic(tmp_path: Path) -> None:
    first = tmp_path / "a.csv"
    second = tmp_path / "b.csv"
    assert run_invoice(first).exit_code == 0
    assert run_invoice(second).exit_code == 0
    assert first.read_bytes() == second.read_bytes()


def test_invoice_json_format(tmp_path: Path) -> None:
    out = tmp_path / "invoice.json"
    result = run_invoice(out, "--format", "json")
    assert result.exit_code == 0, result.output
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["total"] == "26.25"
    assert payload["currency"] == "USD"
    assert [line["meter"] for line in payload["lines"]] == ["api_calls", "storage_gb"]
    assert payload["lines"][0] == {"meter": "api_calls", "quantity": "1750", "amount": "13.75"}


def test_format_inferred_from_out_suffix(tmp_path: Path) -> None:
    out = tmp_path / "invoice.json"
    result = run_invoice(out)
    assert result.exit_code == 0, result.output
    assert json.loads(out.read_text(encoding="utf-8"))["total"] == "26.25"


def test_missing_events_file_fails(tmp_path: Path) -> None:
    result = runner.invoke(
        app,
        [
            "invoice",
            "--events",
            str(tmp_path / "nope.jsonl"),
            "--rules",
            str(EXAMPLES / "pricing.json"),
            "--out",
            str(tmp_path / "o.csv"),
        ],
    )
    assert result.exit_code != 0


def test_unknown_meter_exits_with_error(tmp_path: Path) -> None:
    events = tmp_path / "events.jsonl"
    events.write_text(
        '{"id": "x", "meter": "ghost", "timestamp": "2024-01-01T12:00:00Z", "quantity": 1}\n',
        encoding="utf-8",
    )
    out = tmp_path / "invoice.csv"
    result = runner.invoke(
        app,
        [
            "invoice",
            "--events",
            str(events),
            "--rules",
            str(EXAMPLES / "pricing.json"),
            "--out",
            str(out),
        ],
    )
    assert result.exit_code == 1
    assert "no pricing rule" in result.output
    assert not out.exists()
