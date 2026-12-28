from collections.abc import Callable
from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from app.features.buyer import TaskConflict, permanent_owner, task_details
from app.features.access import OFFICER_ROLES, AccessDenied, require_screen
from app.schemas.auth import Screen
from app.features.notifications import task_update
from app.repositories import buyer, generation
from app.repositories.access import assigned_rscs
from app.rules.recovery import completion_outcome
from app.rules.tasks import eligible_actions, officer_version
from app.rules.buyer import deadline, matches, matches_deadline, search_items, work_item, worklist_order
from app.schemas.buyer import OpenTask, Scope
from app.schemas.officer import ExecutionItem, OfficerBatch, OfficerChange, OfficerFilters, OfficerPage, OfficerScope


def identity(session: Session) -> tuple[str, str]:
    actor = require_screen(session, Screen.OFFICER)
    if actor.role not in OFFICER_ROLES:
        raise AccessDenied
    return actor.user_id, actor.role


def officer_id(session: Session) -> str:
    return identity(session)[0]


def scope(session: Session, now: datetime) -> OfficerScope:
    user = officer_id(session)
    return OfficerScope(
        categories=buyer.categories(session, user, now.date()),
        rscs=sorted(session.scalars(assigned_rscs(user))),
    )


def worklist(session: Session, now: datetime, filters: OfficerFilters) -> OfficerPage:
    user = officer_id(session)
    today = now.date()
    items = []
    for po, article, vendor, task in buyer.inventory(session, user, now, filters, filters.task_id, officer=True):
        item = work_item(po, article, vendor, task, today)
        if not item:
            continue
        if filters.due_date and item.due_date != filters.due_date:
            continue
        if matches(item, filters, today) and matches_deadline(item, filters, today):
            items.append(item)
    if filters.search:
        items = search_items(items, filters.search)
    items.sort(key=worklist_order)
    start = (filters.page - 1) * filters.page_size
    records = items[start:start + filters.page_size]
    return OfficerPage(
        records=records, vendors=buyer.vendor_options(session), total=len(items), page=filters.page, page_size=filters.page_size,
        eligible={item.task_id: item.status for item in items},
        deadlines={item.task_id: deadline(item.status, item.due_date, today) for item in records},
    )


def details(session: Session, now: datetime, task_id: str) -> OpenTask | None:
    row = next(buyer.inventory(session, officer_id(session), now, Scope(), task_id, officer=True), None)
    if not row:
        return None
    po, article, vendor, task = row
    item = work_item(po, article, vendor, task, now.date())
    return task_details(session, now, po, task, item) if item else None


def review(session: Session, now: datetime, ids: list[str]) -> list[ExecutionItem]:
    wanted = set(ids)
    rows = {}
    for po, article, vendor, task in buyer.inventory(session, officer_id(session), now, Scope(), officer=True):
        if task.task_id not in wanted:
            continue
        item = work_item(po, article, vendor, task, now.date())
        if item:
            rows[item.task_id] = ExecutionItem(
                item=item, updated_at=task.updated_at, location=po.location,
                eligible=item.action in eligible_actions(po, item.alert, now.date()),
            )
    if len(rows) != len(ids) or len({row.item.status for row in rows.values()}) != 1:
        raise TaskConflict("Selection changed. Refresh and select tasks with the same status.")
    return [rows[key] for key in ids]


def execute(session: Session, request: OfficerBatch | OfficerChange, clock: Callable[[], datetime]) -> None:
    changes = request.changes if isinstance(request, OfficerBatch) else [request]
    with session.begin():
        user, role = identity(session)
        buyer.lock_lines(session, user, clock().date(), [row.task_id for row in changes])
        now = clock()
        lines = set()
        updates = []
        routes = generation.permanent_buyer_routes(session)
        for change in changes:
            row = next(buyer.inventory(session, user, now, Scope(), change.task_id, officer=True), None)
            if not row:
                raise TaskConflict(f"{change.task_id}: no longer open or assigned to you. Refresh the worklist.")
            po, article, vendor, current = row
            key = po.rsc_number_article_id__po_id
            if (current.status != change.status or current.updated_at != change.updated_at
                    or current.updated_at >= now or key in lines
                    or buyer.has_later_version(session, change.task_id, current.updated_at)):
                raise TaskConflict(f"{change.task_id}: version conflict. Refresh and review again.")
            lines.add(key)
            if not work_item(po, article, vendor, current, now.date()):
                raise TaskConflict(f"{change.task_id}: inventory is no longer eligible.")
            try:
                owner = permanent_owner(session, routes, po)
                version = officer_version(current, po, change, user, role, now, owner)
                if version.status == "Completed":
                    completion_outcome(current, po, user, now.date())
            except ValueError as error:
                raise ValueError(f"{change.task_id}: {error}") from error
            updates.append((po, version, task_update(current, version, article, owner)))

        for po, version, notice in updates:
            session.add(version)
            if notice:
                session.add(notice)
            if version.status == "Completed":
                po.qty = 0
                po.inventory_cost = Decimal(0)
