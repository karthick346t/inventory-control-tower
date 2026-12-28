from dataclasses import dataclass
from decimal import Decimal
from datetime import date, datetime, timedelta

from app.core.inventory_config import Action, ActionWindow, InventoryConfig, inventory_rules
from app.models import PurchaseOrder, TaskVersion
from app.schemas.buyer import TaskChange
from app.schemas.officer import OfficerChange


@dataclass(frozen=True)
class DueDates:
    earliest: date
    suggested: date
    latest: date


def due_dates(
    action: Action, today: date, stop_sell: date, code_date: date,
    rules: InventoryConfig = inventory_rules,
) -> DueDates:
    """Return inclusive calendar bounds. Action eligibility is checked separately."""
    rule = rules.task.due_dates[action]
    anchor = {"today": today, "stop_sell_date": stop_sell, "code_date": code_date}[rule.anchor]
    latest = anchor + timedelta(days=rule.latest_days)
    if latest < today:
        raise ValueError("No remaining due date for this action")
    suggested = anchor + timedelta(days=rule.suggestion_days)
    return DueDates(today, suggested if suggested > today else latest, latest)


def action_window(po: PurchaseOrder, today: date, rules: InventoryConfig) -> ActionWindow | None:
    if not (po.po_date_received and po.stop_sell_date and po.code_date):
        return None
    if today < po.po_date_received or not po.po_date_received <= po.stop_sell_date <= po.code_date:
        return None
    for window in rules.buyer_action.windows:
        start = getattr(po, window.start)
        if today > start or (today == start and window.inclusive):
            return window
    return None


def actions_in_window(po: PurchaseOrder, today: date, rules: InventoryConfig) -> list[Action]:
    window = action_window(po, today, rules)
    return window.allowed if window else []


def remaining_cost(po: PurchaseOrder) -> Decimal:
    return po.inventory_cost if po.qty else Decimal(0)


def eligible_actions(
    po: PurchaseOrder, alert: str, today: date, rules: InventoryConfig = inventory_rules,
) -> list[Action]:
    if alert not in rules.task.buyer_action_alerts or po.qty is None or po.qty < 0:
        return []
    return [
        action for action in actions_in_window(po, today, rules)
        if action not in rules.buyer_action.requires_true_po_flag or po.vendor_return_allowed is True
    ]


def edited_version(
    current: TaskVersion, po: PurchaseOrder, *, actor_id: str, role: str,
    updated_at: datetime, today: date, comment: str | None = None,
    due_date: date | None = None, replacement: Action | None = None,
    rules: InventoryConfig = inventory_rules,
) -> TaskVersion:
    """Build an unsaved version from the latest authorized assignment without mutating it."""
    revision = rules.task.action_revision
    if current.status not in revision.from_statuses or not current.action_type:
        raise ValueError("Expected an open assignment")
    if current.rsc_number_article_id__po_id != po.rsc_number_article_id__po_id:
        raise ValueError("Mismatched PO line")
    if updated_at.utcoffset() is None or current.updated_at.utcoffset() is None:
        raise ValueError("Task timestamps must be timezone-aware")
    if updated_at <= current.updated_at:
        raise ValueError("A later timezone-aware timestamp is required")
    if not actor_id or current.alert_type not in rules.task.buyer_action_alerts:
        raise ValueError("Expected an actor and an eligible alert")
    if role != "Buyer":
        if role not in {"QC Officer", "IC Officer"} or current.officer_user_id != actor_id:
            raise ValueError("Expected the assigned officer")
        if replacement is not None or due_date is not None:
            raise ValueError("Officers can only comment")
    if comment and len(comment) > TaskVersion.comment.type.length:
        raise ValueError("Comment exceeds the task comment limit")
    if not (comment and comment.strip()) and replacement is None and due_date is None:
        raise ValueError("No edit supplied")

    action = current.action_type
    if action not in rules.buyer_action.options:
        raise ValueError("Unknown assigned action")
    if replacement is not None:
        if not (comment and comment.strip()):
            raise ValueError("Add a comment explaining the action replacement.")
        allowed = eligible_actions(po, current.alert_type, today, rules)
        if replacement not in allowed or action in actions_in_window(po, today, rules):
            raise ValueError("Only an invalid action can be replaced with an eligible action")
        action = replacement

    if replacement is not None or due_date is not None:
        dates = due_dates(action, today, po.stop_sell_date, po.code_date, rules)
        due_date = due_date or dates.suggested
        if not dates.earliest <= due_date <= dates.latest:
            raise ValueError("Due date outside the allowed range")

    values = {column.name: getattr(current, column.name) for column in TaskVersion.__table__.columns}
    values.update(
        updated_at=updated_at, executed_user_id=actor_id, comment=comment,
        qty=po.qty, inventory_cost=remaining_cost(po),
        action_type=action, due_date=due_date or current.due_date,
    )
    if replacement is not None:
        values.update(status=revision.next_status, action_details=None)
    return TaskVersion(**values)


def buyer_version(
    current: TaskVersion, po: PurchaseOrder, change: TaskChange, actor: str, now: datetime, alert: str,
    owner: str,
) -> TaskVersion:
    """Validate a Buyer confirmation against locked inventory and build an append-only event."""
    today = now.date()
    if now <= current.updated_at or (po.article_id, po.rsc_number, po.po_id) != (
        current.article_id, current.rsc_number, current.po_id,
    ):
        raise ValueError("Check the task timestamp and inventory linkage.")
    if change.action not in eligible_actions(po, alert, today):
        raise ValueError("Action is no longer eligible. Review the available actions.")
    if (change.action == "Markdown") != (change.markdown_percentage is not None):
        raise ValueError("Supply a percentage only for Markdown.")
    if current.status == "Pending":
        limits = inventory_rules.task
        if change.markdown_percentage is not None and not (
            limits.markdown_min <= change.markdown_percentage <= limits.markdown_max
        ):
            raise ValueError("Markdown percentage outside the dispatch range.")
        bounds = due_dates(change.action, today, po.stop_sell_date, po.code_date)
        if not bounds.earliest <= change.due_date <= bounds.latest:
            raise ValueError("Due date outside the allowed range")
        return TaskVersion(
            task_id=current.task_id, updated_at=now, status="Assigned", executed_user_id=actor,
            buyer_user_id=owner, officer_user_id=current.officer_user_id,
            rsc_number_article_id__po_id=po.rsc_number_article_id__po_id,
            article_id=po.article_id, rsc_number=po.rsc_number, po_id=po.po_id,
            qty=po.qty, inventory_cost=remaining_cost(po), alert_type=alert, action_type=change.action,
            action_details=change.markdown_percentage, due_date=change.due_date, comment=change.comment,
        )

    replacement = change.action if change.action != current.action_type else None
    if not replacement and change.action == "Markdown" and change.markdown_percentage != current.action_details:
        raise ValueError("Confirmed Markdown percentage is locked.")
    version = edited_version(
        current, po, actor_id=actor, role="Buyer", updated_at=now, today=today,
        due_date=change.due_date if replacement or change.due_date != current.due_date else None,
        replacement=replacement, comment=change.comment,
    )
    version.buyer_user_id = owner
    version.alert_type = alert
    return version


def officer_version(
    current: TaskVersion, po: PurchaseOrder, change: OfficerChange, officer: str, role: str, now: datetime,
    owner: str,
) -> TaskVersion:
    if current.status == "In Progress" and not change.comment:
        raise ValueError("A comment is required for an In Progress task.")
    if current.status == change.target:
        version = edited_version(
            current, po, actor_id=officer, role=role,
            today=now.date(), updated_at=now, comment=change.comment,
        )
        version.buyer_user_id = owner
        return version
    if current.status == "Assigned" and change.target != "In Progress":
        raise ValueError("Start the task before completing it.")
    if current.status == "Assigned" and current.action_type not in eligible_actions(po, current.alert_type, now.date()):
        raise ValueError("Action unavailable. Ask the Buyer to revise it.")
    values = {col.name: getattr(current, col.name) for col in TaskVersion.__table__.columns}
    values.update(buyer_user_id=owner, status=change.target, updated_at=now, executed_user_id=officer, comment=change.comment)
    values.update(qty=po.qty, inventory_cost=remaining_cost(po))
    return TaskVersion(**values)
