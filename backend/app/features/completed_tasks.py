from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import RowMapping, Select
from sqlalchemy.orm import Session

from app.core.inventory_config import inventory_rules
from app.features.access import TASK_ROLES, AccessDenied, current_user, require_screen
from app.repositories.access import assigned_rscs
from app.schemas.auth import Screen
from app.repositories import completed_tasks as repository
from app.schemas.completed_tasks import (
    CompletedTask, FinancialOutcome, FreshnessTimeline, Header, HistoryEvent,
    LocationAndVendor, Product, TaskDetails, TaskFilters, TaskPage,
)


def scoped_query(session: Session, today: date, zone: ZoneInfo, task_id: str | None = None,
                 categories: list[str] | None = None, cutoff: datetime | None = None) -> Select:
    user = require_screen(session, Screen.COMPLETED)
    if user.role not in TASK_ROLES:
        raise AccessDenied
    return repository.visible_tasks(user.user_id, user.role, today, zone, task_id, categories, cutoff)


def list_tasks(session: Session, filters: TaskFilters, today: date, zone: ZoneInfo,
               cutoff: datetime | None = None) -> TaskPage:
    query = scoped_query(session, today, zone, categories=filters.categories, cutoff=cutoff)
    days = inventory_rules.reporting_defaults.completed_task_days
    start = today - timedelta(days=days - 1)
    if filters.from_date is None and filters.to_date is None:
        filters = filters.model_copy(update={"from_date": start, "to_date": today})
    rows, total = repository.task_page(session, query, filters)
    options = session.scalars(assigned_rscs(current_user(session).user_id))
    return TaskPage(
        default_from_date=start, default_to_date=today, rsc_options=sorted(options),
        records=[CompletedTask.model_validate(row) for row in rows],
        total=total, page=filters.page, page_size=filters.page_size,
    )


def attribution(row: RowMapping, previous: RowMapping | None = None) -> str:
    if not row.executed_user_id:
        return "missing"
    buyer = row.role_name == "Buyer" and row.status in {"Assigned", "In Progress"}
    assigned_comment = (
        row.status == "Assigned" and previous is not None and previous.status == "Assigned"
        and bool(row.comment) and row.officer_user_id == previous.officer_user_id
        and row.due_date == previous.due_date and row.action_type == previous.action_type
        and row.action_details == previous.action_details
    )
    officer = (
        row.role_name in {"QC Officer", "IC Officer"}
        and row.executed_user_id == row.officer_user_id
        and (row.status in {"In Progress", "Completed"} or assigned_comment)
    )
    return "recorded" if buyer or officer else "invalid"


def history_events(rows: list[RowMapping], zone: ZoneInfo) -> list[HistoryEvent]:
    events: list[HistoryEvent] = []
    for index, row in enumerate(rows):
        author = attribution(row, rows[index - 1] if index else None)
        event = HistoryEvent(
            updated_at=row.updated_at.astimezone(zone),
            status=row.status,
            user_name=row.user_name if author == "recorded" else None,
            role_name=row.role_name if author == "recorded" else None,
            attribution=author,
            comment=row.comment,
            due_date=row.due_date,
            action_type=row.action_type,
            markdown_percentage=row.action_details if row.action_type == "Markdown" else None,
            changed_fields=[],
        )
        if events:
            previous = events[-1]
            event.changed_fields = [
                field for field in ("due_date", "action_type", "markdown_percentage")
                if getattr(previous, field) != getattr(event, field)
            ]
        events.append(event)
    return events[::-1]


def view_task(session: Session, task_id: str, today: date, zone: ZoneInfo,
              categories: list[str] | None = None, cutoff: datetime | None = None) -> TaskDetails | None:
    query = scoped_query(session, today, zone, task_id, categories, cutoff)
    row = repository.task_detail(session, query)
    if row is None:
        return None
    history = repository.task_history(session, task_id, row.completed_at)
    recovered = row.value_recovered
    return TaskDetails(
        header=Header(
            alert_type=row.alert_type, status="Completed", due_date=row.due_date,
            completed_at=row.completed_at.astimezone(zone),
        ),
        product=Product(
            task_id=row.task_id, article_id=row.article_id,
            article_description=row.article_name, quantity=row.qty,
        ),
        freshness_timeline=FreshnessTimeline(
            po_scheduled_date=row.po_scheduled_date, date_received=row.po_date_received,
            stop_sell_date=row.stop_sell_date, code_date=row.code_date,
        ),
        location_and_vendor=LocationAndVendor(
            po_id=row.po_id, vendor_name=row.vendor_name, rsc=row.rsc,
            storage_location=row.location,
        ),
        financial_outcome=FinancialOutcome(
            cost_at_risk=row.inventory_cost, action_type=row.action_type,
            markdown_percentage=row.markdown_percentage, value_recovered=recovered,
            shrink=row.inventory_cost - recovered if recovered is not None else None,
        ),
        action_history=history_events(history, zone),
    )
