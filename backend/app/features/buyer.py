from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from app.features.completed_tasks import AccessDenied, development_user, history_events
from app.models import PurchaseOrder, TaskVersion
from app.repositories import buyer, completed_tasks
from app.rules.buyer import alert_type, deadline, matches, projected_loss, recommendation, search_items, work_item
from app.rules.leadership import percentage
from app.core.inventory_config import inventory_rules
from app.rules.tasks import actions_in_window, buyer_version, due_dates
from app.schemas.buyer import (
    BuyerInsights, DateBounds, Distribution, OpenTask, ReviewItem, ReviewRequest, Scope, TaskChanges,
    TaskReview, WorkItem, Worklist, WorklistFilters,
)
from app.schemas.completed_tasks import FreshnessTimeline, LocationAndVendor, Product
from app.schemas.leadership import Severity


def buyer_id(session: Session) -> str:
    user_id, role = development_user(session, "1")
    if role != "Buyer":
        raise AccessDenied
    return user_id


def categories(session: Session, now: datetime) -> dict[str, str]:
    return buyer.categories(session, buyer_id(session), now.date())


def insights(session: Session, now: datetime, filters: Scope) -> BuyerInsights:
    user = buyer_id(session)
    today = now.date()
    rscs = sorted(session.scalars(completed_tasks.assigned_rscs(user)))
    groups = {rsc: Distribution(rsc=rsc) for rsc in rscs}
    values = dict.fromkeys(("Low", "Medium", "High"), Decimal(0))
    inventory = Decimal(0)
    for po, _, _, task in buyer.inventory(session, user, now, filters):
        alert = alert_type(po, today)
        if not alert:
            continue
        inventory += po.inventory_cost
        if not filters.rscs or po.rsc_number in filters.rscs:
            values[alert] += po.inventory_cost
        if alert == "Low":
            continue
        group = groups[po.rsc_number]
        group.risk += po.inventory_cost
        condition = deadline(task.status, task.due_date, today) if task else None
        if condition:
            exposure = group.overdue if condition == "overdue" else group.today
            exposure.count += 1
            exposure.cost += po.inventory_cost
    pie_total = sum(values.values(), Decimal(0))
    return BuyerInsights(
        inventory=inventory, at_risk=sum((g.risk for g in groups.values()), Decimal(0)),
        distribution=list(groups.values()), rscs=rscs,
        vendors=buyer.vendor_options(session, user, today, filters),
        severity=[Severity(severity=name, value=value, percentage=percentage(value, pie_total))
                  for name, value in values.items()],
    )


def worklist(session: Session, now: datetime, filters: WorklistFilters) -> Worklist:
    user = buyer_id(session)
    today = now.date()
    items = []
    for po, article, vendor, task in buyer.inventory(session, user, now, filters, require_task=True):
        item = work_item(po, article, vendor, task, today)
        if item and matches(item, filters, today):
            items.append(item)
    if filters.search:
        items = search_items(items, filters.search)
    items.sort(key=lambda row: (row.alert != "High", -row.cost, row.freshness, row.task_id))
    start = (filters.page - 1) * filters.page_size
    pending_ids = [item.task_id for item in items if item.status == "Pending"]
    return Worklist(
        records=items[start:start + filters.page_size], total=len(items), page=filters.page,
        page_size=filters.page_size, pending_ids=pending_ids, pending=len(pending_ids),
        critical=sum(item.alert == "High" for item in items),
        at_risk=sum((item.cost for item in items), Decimal(0)), projected=projected_loss(items, today),
        rscs=sorted(session.scalars(completed_tasks.assigned_rscs(user))),
        vendors=buyer.vendor_options(session, user, today, filters),
    )


def details(session: Session, now: datetime, task_id: str, selected: list[str]) -> OpenTask | None:
    row = next(buyer.inventory(session, buyer_id(session), now, Scope(categories=selected), task_id), None)
    if not row:
        return None
    po, article, vendor, task = row
    today = now.date()
    item = work_item(po, article, vendor, task, today)
    if not item:
        return None
    history = completed_tasks.task_history(session, task_id, task.updated_at)
    return OpenTask(
        **review_item(session, po, task, item, today).model_dump(),
        product=Product(task_id=task_id, article_id=po.article_id, article_description=article, quantity=po.qty),
        freshness_timeline=FreshnessTimeline(
            po_scheduled_date=po.po_scheduled_date, date_received=po.po_date_received,
            stop_sell_date=po.stop_sell_date, code_date=po.code_date,
        ),
        location_and_vendor=LocationAndVendor(
            po_id=po.po_id, vendor_name=vendor, rsc=po.rsc_number, storage_location=po.location,
        ),
        action_history=history_events(history, now.tzinfo),
    )


def review_item(
    session: Session, po: PurchaseOrder, task: TaskVersion, item: WorkItem, today: date,
) -> ReviewItem:
    preferred, allowed = recommendation(po, item.alert, today)
    officers = buyer.mapped_officers(session, po)
    officer = officers[0] if len(officers) == 1 and officers[0].user_id == task.officer_user_id else None
    return ReviewItem(
        markdown_min=inventory_rules.task.markdown_min, markdown_max=inventory_rules.task.markdown_max,
        updated_at=task.updated_at, officer_id=officer.user_id if officer else None,
        revision_required=task.status != "Pending" and task.action_type not in actions_in_window(po, today, inventory_rules),
        item=item, officer=officer.user_name if officer else None, recommended=preferred,
        available={
            action: DateBounds.model_validate(
                due_dates(action, today, po.stop_sell_date, po.code_date), from_attributes=True,
            ) for action in allowed
        },
    )


def review(session: Session, now: datetime, request: ReviewRequest) -> TaskReview:
    scope = Scope(categories=request.categories)
    wanted = set(request.task_ids)
    items = {}
    for po, article, vendor, task in buyer.inventory(session, buyer_id(session), now, scope, require_task=True):
        if task.task_id not in wanted or task.status != "Pending":
            continue
        item = work_item(po, article, vendor, task, now.date())
        if item:
            items[task.task_id] = review_item(session, po, task, item, now.date())
    if len(items) != len(request.task_ids):
        raise TaskConflict("Selection changed. Review your worklist again.")
    return TaskReview(
        items=[items[key] for key in request.task_ids],
        total=sum((item.item.cost for item in items.values()), Decimal(0)),
    )


class TaskConflict(Exception):
    """The review no longer matches the current task or its routing."""


def save_changes(session: Session, batch: TaskChanges, clock: Callable[[], datetime]) -> None:
    with session.begin():
        user = buyer_id(session)
        buyer.lock_lines(session, user, clock().date(), [row.task_id for row in batch.changes])
        now = clock()
        versions: list[TaskVersion] = []
        lines: set[str] = set()
        for change in batch.changes:
            row = next(buyer.inventory(session, user, now, Scope(), change.task_id), None)
            if not row:
                raise AccessDenied
            po, _, _, current = row
            key = po.rsc_number_article_id__po_id
            if (not current or current.updated_at != change.updated_at or current.status != change.status
                    or key in lines or buyer.has_later_version(session, change.task_id, current.updated_at)):
                raise TaskConflict("Task changed or has later versions. Refresh and review it again.")
            lines.add(key)
            officers = buyer.mapped_officers(session, po)
            if (len(officers) != 1 or officers[0].user_id != current.officer_user_id
                    or current.officer_user_id != change.officer_id):
                raise TaskConflict("Officer mapping unavailable or conflicting. Review the assignment.")
            alert = alert_type(po, now.date())
            if alert not in inventory_rules.task.buyer_action_alerts:
                raise TaskConflict("Inventory is no longer eligible.")
            versions.append(buyer_version(current, po, change, user, now, alert))
        session.add_all(versions)
