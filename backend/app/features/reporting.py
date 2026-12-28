from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy.orm import Session

from app.core.inventory_config import inventory_rules
from app.models import LeadershipSnapshot, PurchaseOrder, TaskVersion, VendorPerformance
from app.repositories import reporting
from app.rules.buyer import alert_type
from app.rules.recovery import action_outcome
from app.rules.tasks import eligible_actions
from app.rules.vendor_performance import VendorMetrics, monthly_performance
from app.schemas.completed_tasks import round_cad


class ReportingError(Exception):
    """A safe validation summary for the local reporting runner."""


@dataclass(frozen=True)
class Summary:
    saved: int
    issues: Counter[str] = field(default_factory=Counter)

    @property
    def unavailable(self) -> int:
        return sum(self.issues.values())


def vendor_values(metrics: VendorMetrics) -> dict[str, int] | None:
    values = {
        "on_time_delivery_pct": metrics.on_time_pct, "vendor_return_pct": metrics.vendor_return_pct,
        "dump_pct": metrics.dump_pct, "donate_pct": metrics.donate_pct, "performance_score": metrics.score,
    }
    if any(value is None for value in values.values()):
        return None
    rounded = {key: int(value.to_integral_value(rounding=ROUND_HALF_UP)) for key, value in values.items()}
    return {"total_po": metrics.received_lines, **rounded}


def refresh_vendors(session: Session, cutoff: datetime) -> Summary:
    """Carry forward delivery observations and rebuild monthly task shares."""
    today = cutoff.date()
    previous = {(row.vendor_id, row.rsc_number): row for row in
                reporting.previous_snapshots(session, VendorPerformance, today)}
    lines = defaultdict(dict)
    events = defaultdict(list)
    for po in reporting.receipts(session, today):
        lines[po.vendor_id, po.rsc_number][po.rsc_number_article_id__po_id] = po
    for task, po, _, completed_at in reporting.completions(session, cutoff):
        key = po.vendor_id, po.rsc_number
        lines[key][po.rsc_number_article_id__po_id] = po
        if po.po_date_received > completed_at.astimezone(cutoff.tzinfo).date():
            raise ReportingError("Completion precedes its receipt.")
        events[key].append(task)

    rows = []
    issues = Counter()
    for key in previous.keys() | lines.keys():
        orders = lines[key].values()
        try:
            metrics = monthly_performance(orders, events[key], today, baselines=previous).get(key)
            values = vendor_values(metrics) if metrics else None
        except ValueError:
            issues["invalid_input"] += 1
            continue
        if values is None:
            issues["missing_mean"] += 1
            continue
        rows.append(dict(vendor_id=key[0], rsc_number=key[1], date=today, **values))
    reporting.upsert(session, VendorPerformance, rows)
    return Summary(len(rows), issues)


FINANCIAL_FIELDS = (
    "markdown_recovered", "markdown_lost", "donate_lost", "dump_lost", "vendor_return_recovered",
)


def totals(values: dict[str, Decimal]) -> tuple[Decimal, Decimal]:
    return (
        values["markdown_recovered"] + values["vendor_return_recovered"],
        values["markdown_lost"] + values["donate_lost"] + values["dump_lost"],
    )


def recognize(values: dict[str, Decimal], task: TaskVersion, po: PurchaseOrder, completed: date) -> None:
    cost = task.inventory_cost
    action = task.action_type
    if cost < 0 or completed < po.po_date_received:
        raise ReportingError("Invalid historical completion cost or receipt date.")
    if action in inventory_rules.recovery.full_loss_after_stop_sell and completed > po.stop_sell_date:
        if action == "Vendor Return":
            raise ReportingError("Late Vendor Return loss has no reporting column.")
        values["markdown_lost"] += cost
        return
    if action not in eligible_actions(po, task.alert_type, completed):
        raise ReportingError("Ineligible historical completion requires review.")
    try:
        recovered, lost = action_outcome(task, cost)
    except ValueError as exc:
        raise ReportingError("Invalid historical Markdown percentage.") from exc
    if action == "Vendor Return":
        values["vendor_return_recovered"] += recovered
    elif action == "Markdown":
        values["markdown_recovered"] += recovered
        values["markdown_lost"] += lost
    elif action == "Donate":
        values["donate_lost"] += lost
    elif action == "Dump":
        values["dump_lost"] += lost


def refresh_leadership(session: Session, cutoff: datetime) -> Summary:
    today = cutoff.date()
    previous = {(row.rsc_number, row.category_id): row for row in
                reporting.previous_snapshots(session, LeadershipSnapshot, today)}
    inventory = defaultdict(lambda: dict.fromkeys(("Low", "Medium", "High"), Decimal(0)))
    for po, category in reporting.inventory(session, today):
        severity = alert_type(po, today)
        if not severity or po.inventory_cost < 0:
            raise ReportingError("Invalid inventory dates or cost.")
        inventory[po.rsc_number, category][severity] += po.inventory_cost

    financials = defaultdict(lambda: dict.fromkeys(FINANCIAL_FIELDS, Decimal(0)))
    for key, baseline in previous.items():
        values = {field: getattr(baseline, field) for field in FINANCIAL_FIELDS}
        if totals(values) != (baseline.value_recovered, baseline.value_lost):
            raise ReportingError("Baseline financial breakdown does not reconcile.")
        financials[key] = values

    for task, po, category, completed_at in reporting.completions(session, cutoff):
        key = po.rsc_number, category
        completed = completed_at.astimezone(cutoff.tzinfo).date()
        baseline = previous.get(key)
        # Each prior snapshot includes its entire local reporting day.
        if baseline and completed <= baseline.report_date:
            continue
        recognize(financials[key], task, po, completed)

    rows = []
    for rsc, category in inventory.keys() | financials.keys():
        risk = inventory[rsc, category]
        amounts = {name: round_cad(value) for name, value in financials[rsc, category].items()}
        recovered, lost = totals(amounts)
        rows.append(dict(
            rsc_number=rsc, category_id=category, report_date=today,
            low_inventory_value=risk["Low"], medium_inventory_value=risk["Medium"],
            high_inventory_value=risk["High"], value_recovered=recovered, value_lost=lost, **amounts,
        ))
    reporting.upsert(session, LeadershipSnapshot, rows)
    return Summary(len(rows))
