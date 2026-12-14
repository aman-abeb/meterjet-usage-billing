"""Pydantic models for usage events, pricing rules, and invoices."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, model_validator


class UsageEvent(BaseModel):
    """A single metered usage event."""

    id: str = Field(min_length=1)
    meter: str = Field(min_length=1)
    timestamp: datetime
    quantity: Decimal = Field(gt=0)


class Tier(BaseModel):
    """A cumulative pricing tier; ``up_to`` is inclusive, ``None`` means unlimited."""

    up_to: Decimal | None = None
    unit_price: Decimal = Field(ge=0)


class PricingRule(BaseModel):
    """Pricing configuration for one meter."""

    meter: str = Field(min_length=1)
    window_seconds: int | None = Field(default=None, gt=0)
    tiers: list[Tier] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_tiers(self) -> PricingRule:
        previous: Decimal | None = None
        for index, tier in enumerate(self.tiers):
            if tier.up_to is None:
                if index != len(self.tiers) - 1:
                    raise ValueError("only the last tier may be unlimited (up_to: null)")
                continue
            if tier.up_to <= 0:
                raise ValueError("tier up_to must be positive")
            if previous is not None and tier.up_to <= previous:
                raise ValueError("tier up_to values must be strictly increasing")
            previous = tier.up_to
        if self.tiers[-1].up_to is not None:
            raise ValueError("last tier must be unlimited (up_to: null)")
        return self


class PricingCatalog(BaseModel):
    """A set of pricing rules plus the invoice currency."""

    currency: str = Field(default="USD", min_length=1)
    rules: list[PricingRule] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_unique_meters(self) -> PricingCatalog:
        meters = [rule.meter for rule in self.rules]
        if len(set(meters)) != len(meters):
            raise ValueError("duplicate meter in pricing rules")
        return self


class InvoiceLine(BaseModel):
    """One aggregated, priced line item for a meter."""

    meter: str
    quantity: Decimal
    amount: Decimal


class Invoice(BaseModel):
    """A deterministic invoice: lines sorted by meter, total derived from line amounts."""

    currency: str = Field(default="USD", min_length=1)
    lines: list[InvoiceLine] = Field(default_factory=list)
    total: Decimal = Field(default=Decimal("0"))

    @model_validator(mode="after")
    def _finalize(self) -> Invoice:
        self.lines = sorted(self.lines, key=lambda line: line.meter)
        self.total = sum((line.amount for line in self.lines), Decimal("0"))
        return self
