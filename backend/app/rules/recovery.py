from datetime import date
from decimal import Decimal

from sqlalchemy import ColumnElement, Numeric, case

from app.core.inventory_config import InventoryConfig, inventory_rules
from app.models import PurchaseOrder, TaskVersion
from app.rules.tasks import eligible_actions, remaining_cost


def markdown_recovery[Amount: (Decimal, ColumnElement)](
    cost: Amount, percentage: int | ColumnElement,
) -> Amount:
    return cost - cost * percentage * Decimal("0.01")


def completion_outcome(
    task: TaskVersion, po: PurchaseOrder, officer_id: str, today: date,
    rules: InventoryConfig = inventory_rules,
) -> tuple[Decimal, Decimal]:
    """Validate the latest instruction and return recovered and lost CAD before PO clearing."""
    if task.status != "In Progress" or officer_id != task.officer_user_id:
        raise ValueError("Completion requires the assigned officer and an in-progress task")
    if task.rsc_number_article_id__po_id != po.rsc_number_article_id__po_id:
        raise ValueError("Mismatched PO line")
    if task.action_type not in eligible_actions(po, task.alert_type, today, rules):
        raise ValueError("Action has expired or is ineligible")
    return action_outcome(task, remaining_cost(po))


def action_outcome(task: TaskVersion, cost: Decimal) -> tuple[Decimal, Decimal]:
    """Split an eligible action's cost before monetary rounding."""
    if task.action_type == "Vendor Return":
        recovered = cost
    elif task.action_type == "Markdown":
        if task.action_details is None or not 0 <= task.action_details <= 100:
            raise ValueError("Invalid Markdown percentage")
        recovered = markdown_recovery(cost, task.action_details)
    else:
        recovered = Decimal(0)
    return recovered, cost - recovered


def recovered_value(
    cost: ColumnElement[Decimal],
    action: ColumnElement[str],
    percentage: ColumnElement[int],
    completed: ColumnElement[date],
    stop_sell: ColumnElement[date],
    code_date: ColumnElement[date],
    return_allowed: ColumnElement[bool],
) -> ColumnElement[Decimal]:
    """Return unrounded CAD for SQL ordering. Unresolved historical inputs stay null."""
    return case(
        (action.in_(["Donate", "Dump"]), Decimal(0)),
        (action.in_(inventory_rules.recovery.full_loss_after_stop_sell) & (completed > stop_sell), Decimal(0)),
        (completed >= code_date, None),
        ((action == "Vendor Return") & return_allowed, cost),
        (
            (action == "Markdown") & percentage.between(0, 100),
            markdown_recovery(cost, percentage),
        ),
        else_=None,
    ).cast(Numeric(19, 4))
