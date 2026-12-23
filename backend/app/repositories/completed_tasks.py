from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import Date, RowMapping, Select, case, func, or_, select
from sqlalchemy.orm import Session

from app.models import (
    Article, ICTUser, PurchaseOrder, ReallocationRequest, RoleScreen, TaskVersion,
    UserCategory, UserRSC, Vendor,
)
from app.repositories.search import search_priority
from app.rules.recovery import recovered_value
from app.schemas.completed_tasks import TaskFilters


def user_role(session: Session, user_id: str, screen: str) -> str | None:
    return session.scalar(
        select(RoleScreen.role_name)
        .join(ICTUser, ICTUser.role_id == RoleScreen.role_id)
        .where(ICTUser.user_id == user_id, RoleScreen.screen_no == screen)
    )


def permitted_categories(user_id: str, today: date) -> Select:
    request = ReallocationRequest
    approvals = select(request.request_id).where(
        request.requester_user_id == user_id,
        request.category_id == UserCategory.category_id,
        request.action_status == "Approved",
    )
    current = approvals.where(request.from_date <= today, request.till_date >= today)
    return (
        select(UserCategory.category_id)
        .join(ICTUser, ICTUser.user_id == UserCategory.user_id)
        .where(
            UserCategory.user_id == user_id,
            UserCategory.is_active.is_(True),
            or_(
                UserCategory.category_id == ICTUser.category_id,
                ~approvals.exists(),
                current.exists(),
            ),
        )
    )


def completion_events(task_id: str | None, cutoff: datetime | None = None) -> Select:
    task = TaskVersion
    previous = func.lag(task.status).over(partition_by=task.task_id, order_by=task.updated_at)
    versions = select(
        task.task_id, task.updated_at, task.status, previous.label("previous_status")
    )
    if task_id is not None:
        versions = versions.where(task.task_id == task_id)
    if cutoff is not None:
        versions = versions.where(task.updated_at <= cutoff)
    history = versions.subquery().c

    # Later Completed edits must not move the original completion timestamp.
    completed = history.status == "Completed"
    transition = completed & history.previous_status.is_distinct_from("Completed")
    latest = func.max(history.updated_at)
    return (
        select(
            history.task_id,
            func.max(history.updated_at).filter(transition).label("completed_at"),
        )
        .group_by(history.task_id)
        .having(latest == latest.filter(completed))
    )


def assigned_rscs(user_id: str) -> Select:
    return select(UserRSC.rsc_number).where(UserRSC.user_id == user_id)


def visible_tasks(
    user_id: str, role: str, today: date, zone: ZoneInfo, task_id: str | None = None,
    categories: list[str] | None = None, cutoff: datetime | None = None,
) -> Select:
    task, po = TaskVersion, PurchaseOrder
    events = completion_events(task_id, cutoff).subquery()
    local_date = func.date(func.timezone(zone.key, task.updated_at), type_=Date)
    recovered = recovered_value(
        task.inventory_cost, task.action_type, task.action_details, local_date,
        po.stop_sell_date, po.code_date, po.vendor_return_allowed,
    )
    rscs = assigned_rscs(user_id)
    statement = (
        select(
            task.task_id, task.alert_type, task.action_type,
            case((task.action_type == "Markdown", task.action_details)).label("markdown_percentage"),
            task.article_id, Article.article_description.label("article_name"),
            task.rsc_number.label("rsc"), local_date.label("completed_date"),
            recovered.label("value_recovered"), task.updated_at.label("completed_at"),
            task.due_date, task.qty, task.inventory_cost, task.po_id,
            po.po_scheduled_date, po.po_date_received, po.stop_sell_date, po.code_date,
            po.location, po.vendor_id,
        )
        .select_from(task)
        .join(events, (task.task_id == events.c.task_id) & (task.updated_at == events.c.completed_at))
        .join(po, task.rsc_number_article_id__po_id == po.rsc_number_article_id__po_id)
        .join(Article, task.article_id == Article.article_id)
        .where(
            task.alert_type.in_(["Medium", "High"]),
            task.rsc_number.in_(rscs),
            Article.category_id.in_(permitted_categories(user_id, today)),
        )
    )
    if categories and role == "Buyer":
        statement = statement.where(Article.category_id.in_(categories))
    if role != "Buyer":
        statement = statement.where(task.officer_user_id == user_id)
    return statement


def task_page(
    session: Session, statement: Select, filters: TaskFilters, today: date
) -> tuple[list[RowMapping], int]:
    fields = statement.selected_columns
    start, end = filters.from_date, filters.to_date
    if start is None and end is None:
        start, end = today - timedelta(days=29), today
    if start:
        statement = statement.where(fields.completed_date >= start)
    if end:
        statement = statement.where(fields.completed_date <= end)
    if filters.rscs:
        statement = statement.where(fields.rsc.in_(filters.rscs))
    if filters.alert_types:
        statement = statement.where(fields.alert_type.in_(filters.alert_types))
    if filters.action_types:
        statement = statement.where(fields.action_type.in_(filters.action_types))
    relevance = []
    if filters.article_search:
        candidates = statement.with_only_columns(fields.article_id, fields.article_name)
        priority = search_priority(session, candidates, filters.article_search, fields.article_id)
        statement = statement.where(priority.is_not(None))
        relevance.append(priority)

    key = fields[filters.sort_by]
    order = key.desc() if filters.sort_order == "desc" else key.asc()
    offset = (filters.page - 1) * filters.page_size
    page = (
        statement.with_only_columns(
            fields.task_id, fields.alert_type, fields.action_type, fields.markdown_percentage,
            fields.article_id, fields.article_name, fields.rsc, fields.completed_date,
            fields.value_recovered, func.count().over().label("total"),
        )
        .order_by(*relevance, order.nulls_last(), fields.task_id.asc())
        .limit(filters.page_size).offset(offset)
    )
    rows = list(session.execute(page).mappings())
    if rows:
        return rows, rows[0]["total"]
    if offset:
        return [], session.scalar(select(func.count()).select_from(statement.subquery())) or 0
    return [], 0


def task_detail(session: Session, statement: Select) -> RowMapping | None:
    query = statement.add_columns(Vendor.vendor_name).join(
        Vendor, Vendor.vendor_id == PurchaseOrder.vendor_id
    )
    return session.execute(query).mappings().one_or_none()


def task_history(session: Session, task_id: str, completed_at: datetime) -> list[RowMapping]:
    task = TaskVersion
    first_assignment = (
        select(func.min(task.updated_at))
        .where(task.task_id == task_id, task.status == "Assigned")
        .correlate(None).scalar_subquery()
    )
    # A role can grant multiple screens. Join a single name per role.
    roles = (
        select(RoleScreen.role_id, func.min(RoleScreen.role_name).label("role_name"))
        .group_by(RoleScreen.role_id)
        .having(func.count(func.distinct(RoleScreen.role_name)) == 1)
        .subquery()
    )
    query = (
        select(
            task.updated_at, task.status, task.executed_user_id,
            task.officer_user_id, task.comment, task.due_date, task.action_type,
            task.action_details, ICTUser.user_name, roles.c.role_name,
        )
        .select_from(task)
        .outerjoin(ICTUser, task.executed_user_id == ICTUser.user_id)
        .outerjoin(roles, roles.c.role_id == ICTUser.role_id)
        .where(
            task.task_id == task_id, task.status != "Pending",
            task.updated_at.between(first_assignment, completed_at),
        )
        .order_by(task.updated_at)
    )
    return list(session.execute(query).mappings())
