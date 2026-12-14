"""MeterJet: offline deterministic usage-based billing engine."""

from .engine import (
    aggregate_quantity,
    build_invoice,
    dedupe_events,
    load_events,
    load_rules,
    tiered_amount,
)
from .models import (
    Invoice,
    InvoiceLine,
    PricingCatalog,
    PricingRule,
    Tier,
    UsageEvent,
)

__version__ = "0.1.0"

__all__ = [
    "Invoice",
    "InvoiceLine",
    "PricingCatalog",
    "PricingRule",
    "Tier",
    "UsageEvent",
    "aggregate_quantity",
    "build_invoice",
    "dedupe_events",
    "load_events",
    "load_rules",
    "tiered_amount",
]
