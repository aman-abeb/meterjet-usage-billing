# MeterJet

<!-- builder:badges:start -->
[![CI](https://github.com/aman-abeb/meterjet-usage-billing/actions/workflows/ci.yml/badge.svg)](https://github.com/aman-abeb/meterjet-usage-billing/actions/workflows/ci.yml) ![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white) ![License: MIT](https://img.shields.io/badge/license-MIT-green)
<!-- builder:badges:end -->


Offline, deterministic usage-based billing engine: JSONL usage events in, tiered invoice line items out. No SaaS subscription required.

## Features

- **JSONL events in** — one usage event per line (`id`, `meter`, `timestamp`, `quantity`)
- **Idempotent by event id** — duplicate event ids are counted once, so re-running a batch is safe
- **Sliding windows** — optional per-meter trailing window anchored at the latest event, both edges inclusive
- **Tiered pricing** — cumulative tiers with exact `Decimal` math, quantized to cents (`ROUND_HALF_UP`)
- **Deterministic output** — CSV and JSON invoices are byte-identical across runs (no clocks, no randomness, sorted rows and keys)
- **Rich CLI** — a `typer` command that prints a formatted invoice table in the terminal

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # or: pip install -e .

meterjet invoice --events examples/sample.jsonl --rules examples/pricing.json --out invoice.csv
```

## Example

`examples/sample.jsonl` (note the duplicate `api-005` id and the event just outside the 1-hour window):

```jsonl
{"id": "api-001", "meter": "api_calls", "timestamp": "2024-01-01T10:59:59Z", "quantity": 25}
{"id": "api-002", "meter": "api_calls", "timestamp": "2024-01-01T11:00:00Z", "quantity": 50}
{"id": "api-003", "meter": "api_calls", "timestamp": "2024-01-01T11:00:01Z", "quantity": 100}
{"id": "api-004", "meter": "api_calls", "timestamp": "2024-01-01T11:30:00Z", "quantity": 400}
{"id": "api-005", "meter": "api_calls", "timestamp": "2024-01-01T11:45:00Z", "quantity": 600}
{"id": "api-005", "meter": "api_calls", "timestamp": "2024-01-01T11:45:00Z", "quantity": 99999}
{"id": "api-006", "meter": "api_calls", "timestamp": "2024-01-01T12:00:00Z", "quantity": 600}
{"id": "sto-001", "meter": "storage_gb", "timestamp": "2024-01-01T09:00:00Z", "quantity": 120}
{"id": "sto-002", "meter": "storage_gb", "timestamp": "2024-01-01T10:00:00Z", "quantity": 30}
```

`examples/pricing.json`:

```json
{
  "currency": "USD",
  "rules": [
    {
      "meter": "api_calls",
      "window_seconds": 3600,
      "tiers": [
        { "up_to": 1000, "unit_price": "0.010" },
        { "up_to": 10000, "unit_price": "0.005" },
        { "up_to": null, "unit_price": "0.001" }
      ]
    },
    {
      "meter": "storage_gb",
      "tiers": [
        { "up_to": 100, "unit_price": "0.10" },
        { "up_to": null, "unit_price": "0.05" }
      ]
    }
  ]
}
```

Run the invoice command:

```bash
meterjet invoice --events examples/sample.jsonl --rules examples/pricing.json --out invoice.csv
```

Terminal output (rich table):

```
              MeterJet Invoice
╭────────────┬──────────┬────────┬──────────╮
│ Meter      │ Quantity │ Amount │ Currency │
├────────────┼──────────┼────────┼──────────┤
│ api_calls  │     1750 │  13.75 │ USD      │
│ storage_gb │      150 │  12.50 │ USD      │
│ TOTAL      │          │  26.25 │ USD      │
╰────────────┴──────────┴────────┴──────────╯
Invoice written to invoice.csv (csv)
```

Resulting `invoice.csv`:

```csv
meter,quantity,amount,currency
api_calls,1750,13.75,USD
storage_gb,150,12.50,USD
TOTAL,,26.25,USD
```

Use `--format json` (or an `--out` path ending in `.json`) for JSON output with sorted keys and no timestamps.

## How it works

- `src/meterjet/models.py` — Pydantic v2 models: `UsageEvent`, `Tier`, `PricingRule`, `PricingCatalog`, `InvoiceLine`, `Invoice` (lines sorted by meter, total derived from line amounts).
- `src/meterjet/engine.py` — loads JSONL events, deduplicates by event id, aggregates each meter inside its optional sliding window (anchored at the latest event timestamp; `window_start <= ts <= window_end`, both edges inclusive), and applies cumulative tiered pricing with `Decimal` arithmetic quantized to cents.
- `src/meterjet/render.py` — deterministic renderers: CSV (fixed column order plus a `TOTAL` row), JSON (`sort_keys=True`), and the rich table.
- `src/meterjet/cli.py` — the `meterjet invoice --events ... --rules ... --out ...` typer command; prints the rich table and writes the invoice file.

Events for meters without a pricing rule are rejected with a clear error instead of being silently dropped.

## Running tests

```bash
pytest
```

The suite covers tier boundary conditions (exact `up_to` values), sliding-window edges (inclusive start/end, anchor at the latest event), duplicate event idempotency, and end-to-end CLI determinism.
