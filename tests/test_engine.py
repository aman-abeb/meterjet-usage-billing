"""Tests for the MeterJet aggregation and tiered pricing engine."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from meterjet.engine import (
    aggregate_quantity,
    build_invoice,
    dedupe_events,
    load_events,
    load_rules,
    tiered_amount,
)
from meterjet.models import PricingCatalog, PricingRule, Tier, UsageEvent

UTC = UTC


def at(hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2024, 1, 1, hour, minute, second, tzinfo=UTC)


def event(event_id: str, meter: str, timestamp: datetime, quantity: str) -> UsageEvent:
    return UsageEvent(id=event_id, meter=meter, timestamp=timestamp, quantity=Decimal(quantity))


TIERS = [
    Tier(up_to=Decimal("1000"), unit_price=Decimal("0.010")),
    Tier(up_to=Decimal("10000"), unit_price=Decimal("0.005")),
    Tier(up_to=None, unit_price=Decimal("0.001")),
]


class TestTieredAmount:
    def test_exact_tier_boundary_stays_in_lower_tier(self) -> None:
        assert tiered_amount(Decimal("1000"), TIERS) == Decimal("10.00")

    def test_just_above_boundary_spills_into_next_tier(self) -> None:
        assert tiered_amount(Decimal("1010"), TIERS) == Decimal("10.05")

    def test_cumulative_across_three_tiers(self) -> None:
        tiers = [
            Tier(up_to=Decimal("100"), unit_price=Decimal("1.00")),
            Tier(up_to=Decimal("200"), unit_price=Decimal("0.50")),
            Tier(up_to=None, unit_price=Decimal("0.10")),
        ]
        assert tiered_amount(Decimal("250"), tiers) == Decimal("155.00")

    def test_zero_quantity_is_free(self) -> None:
        assert tiered_amount(Decimal("0"), TIERS) == Decimal("0.00")

    def test_single_unlimited_tier(self) -> None:
        tiers = [Tier(up_to=None, unit_price=Decimal("0.25"))]
        assert tiered_amount(Decimal("4"), tiers) == Decimal("1.00")


class TestSlidingWindow:
    def test_both_window_edges_are_inclusive(self) -> None:
        events = [
            event("a", "api", at(12, 0, 0), "10"),
            event("b", "api", at(11, 0, 0), "5"),  # exactly at window start
            event("c", "api", at(10, 59, 59), "100"),  # one second before window start
        ]
        assert aggregate_quantity(events, window_seconds=3600) == Decimal("15")

    def test_window_is_anchored_at_latest_event(self) -> None:
        events = [
            event("a", "api", at(11, 30), "7"),
            event("b", "api", at(12, 0), "3"),
            event("c", "api", at(10, 30), "50"),
        ]
        assert aggregate_quantity(events, window_seconds=3600) == Decimal("10")

    def test_window_end_includes_anchor_event(self) -> None:
        events = [event("a", "api", at(12, 0, 0), "42")]
        assert aggregate_quantity(events, window_seconds=60) == Decimal("42")

    def test_no_window_sums_everything(self) -> None:
        events = [event("a", "api", at(1), "1"), event("b", "api", at(23, 59, 59), "2")]
        assert aggregate_quantity(events, window_seconds=None) == Decimal("3")

    def test_empty_events(self) -> None:
        assert aggregate_quantity([], window_seconds=3600) == Decimal("0")


class TestDedupe:
    def test_duplicate_ids_keep_first_occurrence(self) -> None:
        events = [
            event("dup", "api", at(12), "10"),
            event("dup", "api", at(12), "999"),
        ]
        deduped = dedupe_events(events)
        assert len(deduped) == 1
        assert deduped[0].quantity == Decimal("10")

    def test_build_invoice_is_idempotent(self) -> None:
        catalog = PricingCatalog(rules=[PricingRule(meter="api", tiers=TIERS)])
        events = [event("a", "api", at(12), "1500"), event("a", "api", at(12), "1500")]
        first = build_invoice(events, catalog)
        second = build_invoice(events, catalog)
        assert first == second
        assert first.lines[0].quantity == Decimal("1500")
        assert first.total == Decimal("12.50")


class TestBuildInvoice:
    def test_unknown_meter_raises(self) -> None:
        catalog = PricingCatalog(rules=[PricingRule(meter="api", tiers=TIERS)])
        with pytest.raises(ValueError, match="no pricing rule"):
            build_invoice([event("x", "ghost", at(12), "1")], catalog)

    def test_lines_sorted_by_meter_and_total_summed(self) -> None:
        catalog = PricingCatalog(
            currency="EUR",
            rules=[
                PricingRule(meter="zeta", tiers=[Tier(up_to=None, unit_price=Decimal("1"))]),
                PricingRule(meter="alpha", tiers=[Tier(up_to=None, unit_price=Decimal("2"))]),
            ],
        )
        events = [event("1", "zeta", at(12), "3"), event("2", "alpha", at(12), "4")]
        invoice = build_invoice(events, catalog)
        assert [line.meter for line in invoice.lines] == ["alpha", "zeta"]
        assert invoice.total == Decimal("11.00")
        assert invoice.currency == "EUR"

    def test_meter_without_events_is_skipped(self) -> None:
        catalog = PricingCatalog(
            rules=[PricingRule(meter="api", tiers=TIERS), PricingRule(meter="idle", tiers=TIERS)]
        )
        invoice = build_invoice([event("a", "api", at(12), "10")], catalog)
        assert [line.meter for line in invoice.lines] == ["api"]

    def test_empty_events_produce_zero_invoice(self) -> None:
        invoice = build_invoice([], PricingCatalog(rules=[PricingRule(meter="api", tiers=TIERS)]))
        assert invoice.lines == []
        assert invoice.total == Decimal("0")


class TestModels:
    def test_rule_requires_unlimited_last_tier(self) -> None:
        with pytest.raises(ValueError, match="last tier must be unlimited"):
            PricingRule(meter="api", tiers=[Tier(up_to=Decimal("10"), unit_price=Decimal("1"))])

    def test_rule_rejects_non_increasing_tiers(self) -> None:
        tiers = [
            Tier(up_to=Decimal("100"), unit_price=Decimal("1")),
            Tier(up_to=Decimal("50"), unit_price=Decimal("1")),
            Tier(up_to=None, unit_price=Decimal("1")),
        ]
        with pytest.raises(ValueError, match="strictly increasing"):
            PricingRule(meter="api", tiers=tiers)


class TestLoaders:
    def test_load_events_skips_blank_lines(self, tmp_path: Path) -> None:
        path = tmp_path / "events.jsonl"
        path.write_text(
            '{"id": "a", "meter": "api", "timestamp": "2024-01-01T12:00:00Z", "quantity": 5}\n'
            "\n"
            '{"id": "b", "meter": "api", "timestamp": "2024-01-01T12:01:00Z", "quantity": "2.5"}\n',
            encoding="utf-8",
        )
        events = load_events(path)
        assert [e.id for e in events] == ["a", "b"]
        assert events[0].timestamp == at(12)
        assert events[1].quantity == Decimal("2.5")

    def test_load_events_reports_bad_line(self, tmp_path: Path) -> None:
        path = tmp_path / "events.jsonl"
        path.write_text(
            '{"id": "a", "meter": "api", "timestamp": "2024-01-01T12:00:00Z", "quantity": 1}\n'
            "not json\n",
            encoding="utf-8",
        )
        with pytest.raises(ValueError, match="line 2"):
            load_events(path)

    def test_load_rules_accepts_list_or_object(self, tmp_path: Path) -> None:
        rule = {"meter": "api", "tiers": [{"up_to": None, "unit_price": "0.01"}]}
        list_path = tmp_path / "rules_list.json"
        list_path.write_text(json.dumps([rule]), encoding="utf-8")
        object_path = tmp_path / "rules_obj.json"
        object_path.write_text(json.dumps({"currency": "EUR", "rules": [rule]}), encoding="utf-8")
        assert load_rules(list_path).currency == "USD"
        catalog = load_rules(object_path)
        assert catalog.currency == "EUR"
        assert catalog.rules[0].meter == "api"
