from datetime import date, timedelta
from decimal import Decimal

from app.core.inventory_config import inventory_rules
from app.models import PurchaseOrder, TaskVersion
from app.repositories.search import match_rank
from app.rules.tasks import action_window, eligible_actions, remaining_cost
from app.schemas.buyer import Deadline, WorkItem, WorklistFilters


def alert_type(po: PurchaseOrder, today: date) -> str | None:
    thresholds = inventory_rules.alert
    interval = (po.stop_sell_date - po.po_date_received).days
    elapsed = (today - po.po_date_received).days
    if interval <= 0 or elapsed < 0 or po.stop_sell_date > po.code_date:
        return None
    if today > po.stop_sell_date:
        return thresholds.after_stop_sell
    if elapsed * 100 <= Decimal(str(thresholds.low_through_pct)) * interval:
        return "Low"
    if elapsed * 100 <= Decimal(str(thresholds.medium_through_pct)) * interval:
        return "Medium"
    return "High"


def deadline(status: str, due: date, today: date) -> Deadline | None:
    if status not in ("Assigned", "In Progress"):
        return None
    if due < today:
        return "overdue"
    return "today" if due == today else None


def work_item(po: PurchaseOrder, article: str, vendor: str, task: TaskVersion | None,
              today: date) -> WorkItem | None:
    if task is None or task.status not in ("Pending", "Assigned", "In Progress"):
        return None
    alert = alert_type(po, today)
    if alert not in inventory_rules.task.buyer_action_alerts:
        return None
    return WorkItem(
        task_id=task.task_id, alert=alert, article_id=po.article_id, article_name=article,
        status=task.status, action=task.action_type,
        markdown_percentage=task.action_details if task.action_type == "Markdown" else None,
        cost=remaining_cost(po), stop_sell=po.stop_sell_date, freshness=(po.stop_sell_date - today).days,
        quantity=po.qty, due_date=task.due_date, rsc=po.rsc_number, vendor_id=po.vendor_id,
        vendor_name=vendor, po_id=po.po_id, code_date=po.code_date,
    )


def matches_deadline(item: WorkItem, filters: WorklistFilters, today: date) -> bool:
    if not filters.deadline:
        return True
    condition = deadline(item.status, item.due_date, today)
    return condition is not None and filters.deadline in ("both", condition)


def matches(item: WorkItem, filters: WorklistFilters, today: date) -> bool:
    return (
        (not filters.alerts or item.alert in filters.alerts)
        and (not filters.rscs or item.rsc in filters.rscs)
        and (not filters.statuses or item.status in filters.statuses)
        and (not filters.actions or item.action in filters.actions)
        and (filters.min_cost is None or item.cost >= filters.min_cost)
        and (filters.max_cost is None or item.cost <= filters.max_cost)
    )


def search_items(items: list[WorkItem], query: str) -> list[WorkItem]:
    literal = []
    fuzzy = []
    for item in items:
        ranks = (match_rank(query, item.article_id, item.article_name), match_rank(query, item.task_id, ""))
        if 0 in ranks or 1 in ranks:
            literal.append(item)
        elif 2 in ranks:
            fuzzy.append(item)
    return literal or fuzzy


def projected_loss(items: list[WorkItem], today: date) -> Decimal:
    cutoff = today + timedelta(days=inventory_rules.task.exposure_days)
    return sum((item.cost for item in items if today <= item.stop_sell < cutoff), Decimal(0))


def recommendation(po: PurchaseOrder, alert: str, today: date) -> tuple[str | None, list[str]]:
    allowed = eligible_actions(po, alert, today)
    window = action_window(po, today, inventory_rules)
    preferred = next((a for a in window.preference if a in allowed), None) if window else None
    return preferred, allowed


def worklist_order(row: WorkItem) -> tuple[bool, Decimal, int, str]:
    return row.alert != "High", -row.cost, row.freshness, row.task_id
