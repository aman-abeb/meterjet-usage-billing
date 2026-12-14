"""Deterministic aggregation and tiered pricing engine."""

from __future__ import annotations

import json
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from .models import Invoice, InvoiceLine, PricingCatalog, Tier, UsageEvent

CENT = Decimal("0.01")


def load_events(path: str | Path) -> list[UsageEvent]:
    """Load usage events from a JSONL file (one JSON object per line, blank lines ignored)."""
    events: list[UsageEvent] = []
    for lineno, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{path}: invalid JSON on line {lineno}: {exc}") from exc
        try:
            events.append(UsageEvent.model_validate(payload))
        except ValueError as exc:
            raise ValueError(f"{path}: invalid event on line {lineno}: {exc}") from exc
    return events


def load_rules(path: str | Path) -> PricingCatalog:
    """Load pricing rules from JSON: either a list of rules or an object with a "rules" key."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return PricingCatalog(rules=data)
    return PricingCatalog.model_validate(data)


def dedupe_events(events: list[UsageEvent]) -> list[UsageEvent]:
    """Drop duplicate event ids, keeping the first occurrence so re-runs are idempotent."""
    unique: dict[str, UsageEvent] = {}
    for event in events:
        unique.setdefault(event.id, event)
    return list(unique.values())


def aggregate_quantity(events: list[UsageEvent], window_seconds: int | None) -> Decimal:
    """Sum event quantities, optionally restricted to a trailing sliding window.

    The window is anchored at the latest event timestamp and reaches back
    ``window_seconds``; both edges are inclusive.
    """
    if not events:
        return Decimal("0")
    if window_seconds is None:
        return sum((event.quantity for event in events), Decimal("0"))
    window_end = max(event.timestamp for event in events)
    window_start = window_end - timedelta(seconds=window_seconds)
    return sum(
        (event.quantity for event in events if window_start <= event.timestamp <= window_end),
        Decimal("0"),
    )


def tiered_amount(quantity: Decimal, tiers: list[Tier]) -> Decimal:
    """Price ``quantity`` against cumulative tiers, quantized to cents (ROUND_HALF_UP)."""
    amount = Decimal("0")
    covered = Decimal("0")
    for tier in tiers:
        band_end = tier.up_to if tier.up_to is not None else quantity
        band = min(quantity, band_end) - covered
        if band > 0:
            amount += band * tier.unit_price
            covered += band
        if tier.up_to is not None and quantity <= tier.up_to:
            break
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def build_invoice(events: list[UsageEvent], catalog: PricingCatalog) -> Invoice:
    """Build a deterministic invoice: dedupe events, aggregate per meter, apply tiered pricing."""
    deduped = dedupe_events(events)
    known_meters = {rule.meter for rule in catalog.rules}
    unknown = sorted({event.meter for event in deduped} - known_meters)
    if unknown:
        raise ValueError(f"no pricing rule for meter(s): {', '.join(unknown)}")
    lines = []
    for rule in catalog.rules:
        meter_events = [event for event in deduped if event.meter == rule.meter]
        if not meter_events:
            continue
        quantity = aggregate_quantity(meter_events, rule.window_seconds)
        lines.append(
            InvoiceLine(
                meter=rule.meter, quantity=quantity, amount=tiered_amount(quantity, rule.tiers)
            )
        )
    return Invoice(currency=catalog.currency, lines=lines)
