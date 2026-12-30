from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from app.core.inventory_config import inventory_rules
from app.models import LeadershipSnapshot
from app.schemas.leadership import (
    ActionOutcome, Insights, InventoryTotals, MonthlyTrend, RSCResult, Severity,
)


def default_period(today: date, periods: dict[int, list[int]]) -> tuple[int | None, int | None]:
    if inventory_rules.reporting_defaults.leadership_period == "previous_month":
        previous = today.replace(day=1) - timedelta(days=1)
        if previous.month in periods.get(previous.year, []):
            return previous.year, previous.month
    return max(((year, month) for year, months in periods.items() for month in months),
               default=(None, None))


def recovery_band(rate: Decimal) -> Literal["low", "medium", "high"]:
    thresholds = inventory_rules.reporting_defaults
    if rate >= thresholds.recovery_high_pct:
        return "high"
    if rate >= thresholds.recovery_medium_pct:
        return "medium"
    return "low"


def percentage(value: Decimal, total: Decimal) -> Decimal | None:
    return value * 100 / total if total else None


def inventory_totals(rows: list[LeadershipSnapshot]) -> InventoryTotals:
    high = sum(row.high_inventory_value for row in rows)
    risk = high + sum(row.medium_inventory_value for row in rows)
    return InventoryTotals(
        total_inventory=risk + sum(row.low_inventory_value for row in rows),
        critical_inventory=high,
        at_risk=risk,
        recovered=sum(row.value_recovered for row in rows),
        lost=sum(row.value_lost for row in rows),
    )


def action_outcomes(rows: list[LeadershipSnapshot]) -> list[ActionOutcome]:
    return [
        ActionOutcome(
            action="Markdown",
            recovered=sum(row.markdown_recovered for row in rows),
            lost=sum(row.markdown_lost for row in rows),
        ),
        ActionOutcome(
            action="Vendor Return",
            recovered=sum(row.vendor_return_recovered for row in rows),
            lost=None,  # The snapshot has no separate vendor return loss field.
        ),
        ActionOutcome(action="Donate", recovered=0, lost=sum(row.donate_lost for row in rows)),
        ActionOutcome(action="Dump", recovered=0, lost=sum(row.dump_lost for row in rows)),
    ]


def summarize_year(rows: list[LeadershipSnapshot], year: int, month: int | None) -> Insights:
    by_month = defaultdict(list)
    for row in rows:
        by_month[row.report_date.month].append(row)

    trend = []
    for number, snapshots in sorted(by_month.items()):
        monthly = inventory_totals(snapshots)
        trend.append(MonthlyTrend(
            month=number, as_of=max(row.report_date for row in snapshots),
            at_risk=monthly.at_risk, recovered=monthly.recovered, lost=monthly.lost,
        ))

    selected = by_month[month] if month else rows
    totals = inventory_totals(selected) if selected else None
    severity = []
    if totals:
        for label, value in (
            ("Low", totals.total_inventory - totals.at_risk),
            ("Medium", totals.at_risk - totals.critical_inventory),
            ("High", totals.critical_inventory),
        ):
            severity.append(Severity(
                severity=label, value=value, percentage=percentage(value, totals.total_inventory),
            ))
    return Insights(
        year=year, month=month, as_of=max((row.report_date for row in selected), default=None),
        totals=totals, severity=severity, actions=action_outcomes(selected) if selected else [],
        trend=trend,
    )


def rank_rscs(rows: list[LeadershipSnapshot], ranking: str, count: int) -> list[RSCResult]:
    by_rsc = defaultdict(list)
    for row in rows:
        by_rsc[row.rsc_number].append(row)

    records = []
    for rsc, snapshots in sorted(by_rsc.items()):
        recovered = sum(row.value_recovered for row in snapshots)
        lost = sum(row.value_lost for row in snapshots)
        total = recovered + lost
        rate = percentage(recovered, total)
        shrink = percentage(lost, total)
        if rate is not None and shrink is not None:
            # Both outcomes share the denominator, so inclusive recovery floors are shrink ceilings.
            band = recovery_band(rate)
            records.append(RSCResult(
                rsc_number=rsc, as_of=max(row.report_date for row in snapshots),
                recovered=recovered, lost=lost, recovery_pct=rate, recovery_band=band,
                shrink_pct=shrink, shrink_band={"high": "low", "medium": "medium", "low": "high"}[band],
            ))
    # Highest recovery is lowest shrink, so both metrics share one ranking.
    # Stable sorting retains ascending RSC numbers for equal rates in either direction.
    records.sort(key=lambda record: record.recovery_pct, reverse=ranking == "top")
    return records[:count]
