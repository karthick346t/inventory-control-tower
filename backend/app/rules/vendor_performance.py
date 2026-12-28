from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement

from app.core.inventory_config import InventoryConfig, ScoreWeights, inventory_rules
from app.models import PurchaseOrder, TaskVersion, VendorPerformance


def performance_score[Metric: (Decimal, ColumnElement)](
    on_time: Metric, vendor_return: Metric, donate: Metric, dump: Metric,
    weights: ScoreWeights = inventory_rules.vendor_performance.weights,
) -> Metric:
    """Use the same unrounded formula for monthly results and SQL ranking."""
    weighted = (
        on_time * weights.on_time
        + (100 - vendor_return) * weights.vendor_return
        + (100 - donate) * weights.donate
        + (100 - dump) * weights.dump
    )
    return weighted / (weights.on_time + weights.vendor_return + weights.donate + weights.dump)


def delivery_score(
    scheduled: date, received: date, rules: InventoryConfig = inventory_rules,
) -> Decimal:
    delivery = rules.delivery
    late_days = max(0, (received - scheduled).days)
    return max(delivery.minimum_score, delivery.on_time_score - late_days * delivery.penalty_per_late_day)


@dataclass(frozen=True)
class VendorMetrics:
    received_lines: int
    completed_tasks: int
    on_time_pct: Decimal | None
    vendor_return_pct: Decimal | None
    donate_pct: Decimal | None
    dump_pct: Decimal | None
    score: Decimal | None


def monthly_performance(
    lines: Iterable[PurchaseOrder], completions: Iterable[TaskVersion], through: date,
    rules: InventoryConfig = inventory_rules,
    *, baselines: Mapping[tuple[str, str], VendorPerformance] | None = None,
) -> dict[tuple[str, str], VendorMetrics]:
    """Group receipts and actual completion events by vendor and RSC for one month to date.

    Include PO lines from earlier months when tasks on those lines completed this month.
    Supply one completion transition per task, excluding subsequent history edits.
    """
    start = through.replace(day=1)
    previous = baselines or {}
    zone = ZoneInfo(rules.business_clock.local_timezone)
    orders = {po.rsc_number_article_id__po_id: po for po in lines}
    deliveries: dict[tuple[str, str], list[Decimal]] = defaultdict(list)
    tasks: dict[tuple[str, str], list[tuple[str, Decimal]]] = defaultdict(list)
    for po in orders.values():
        key = po.vendor_id, po.rsc_number
        baseline = previous.get(key)
        if baseline and po.po_date_received and po.po_date_received <= baseline.date:
            continue
        if po.po_date_received and start <= po.po_date_received <= through:
            deliveries[key].append(
                delivery_score(po.po_scheduled_date, po.po_date_received, rules)
            )

    seen = set()
    for task in completions:
        if task.status != rules.recovery.recognize_on:
            continue
        if task.updated_at.utcoffset() is None:
            raise ValueError("Completion timestamp must include a timezone")
        if not start <= task.updated_at.astimezone(zone).date() <= through:
            continue
        if task.task_id in seen:
            raise ValueError("Expected one completion event per task")
        seen.add(task.task_id)
        if task.qty == 0:
            continue
        po = orders.get(task.rsc_number_article_id__po_id)
        if po is None or po.qty_received is None or po.qty_received <= 0:
            raise ValueError("Missing matching receipt or positive received quantity")
        if task.action_type not in rules.buyer_action.options or not 0 <= task.qty <= po.qty_received:
            raise ValueError("Invalid completed action or quantity")
        share = Decimal(task.qty) * 100 / po.qty_received
        tasks[po.vendor_id, po.rsc_number].append((task.action_type, share))

    results = {}
    for key in deliveries.keys() | tasks.keys():
        scores = deliveries[key]
        observations = tasks[key]
        baseline = previous.get(key)
        prior_count = baseline.total_po if baseline else 0
        received_lines = prior_count + len(scores)
        # Prior score sums are unavailable, so seed with the stored integer mean.
        prior_points = prior_count * baseline.on_time_delivery_pct if baseline else 0
        if scores:
            on_time = (prior_points + sum(scores, Decimal(0))) / received_lines
        else:
            on_time = Decimal(baseline.on_time_delivery_pct) if baseline else None

        def action_mean(action: str) -> Decimal | None:
            if not observations:
                return None
            total = sum((share for name, share in observations if name == action), Decimal(0))
            return total / len(observations)

        returned = action_mean("Vendor Return")
        donated = action_mean("Donate")
        dumped = action_mean("Dump")
        score = None
        if on_time is not None and returned is not None and donated is not None and dumped is not None:
            score = performance_score(on_time, returned, donated, dumped, rules.vendor_performance.weights)
        results[key] = VendorMetrics(
            received_lines, len(observations), on_time, returned, donated, dumped, score,
        )
    return results
