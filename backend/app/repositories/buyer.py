from collections.abc import Iterator
from datetime import date, datetime

from sqlalchemy import Select, case, func, select
from sqlalchemy.orm import Session, aliased

from app.models import Article, Category, ICTUser, PurchaseOrder, RoleScreen, TaskVersion, UserCategory, UserRSC, Vendor
from app.repositories.access import assigned_rscs, permitted_categories
from app.schemas.buyer import Scope


def categories(session: Session, user_id: str, today: date) -> dict[str, str]:
    primary = select(ICTUser.category_id).where(ICTUser.user_id == user_id).scalar_subquery()
    query = select(Category.category_id, Category.category_name).where(
        Category.category_id.in_(permitted_categories(user_id, today))
    ).order_by(case((Category.category_id == primary, 0), else_=1), Category.category_name)
    return dict(session.execute(query).all())


def inventory_query(user_id: str, today: date, scope: Scope) -> Select:
    po = PurchaseOrder
    query = (
        select(po, Article.article_description, Vendor.vendor_name)
        .join(Article, Article.article_id == po.article_id)
        .join(Vendor, Vendor.vendor_id == po.vendor_id)
        .where(
            po.rsc_number.in_(assigned_rscs(user_id)),
            Article.category_id.in_(permitted_categories(user_id, today)),
            po.po_date_received <= today, po.qty >= 0,
        )
    )
    if scope.categories:
        query = query.where(Article.category_id.in_(scope.categories))
    return query


def vendor_options(session: Session) -> dict[str, str]:
    query = select(Vendor.vendor_id, Vendor.vendor_name).order_by(func.lower(Vendor.vendor_name), Vendor.vendor_id)
    return dict(session.execute(query).all())


def inventory(
    session: Session, user_id: str, now: datetime, scope: Scope,
    task_id: str | None = None, *, require_task: bool = False, officer: bool = False,
) -> Iterator[tuple[PurchaseOrder, str, str, TaskVersion | None]]:
    po = PurchaseOrder
    query = inventory_query(user_id, now.date(), scope)
    if not (require_task or officer or task_id):
        query = query.where(po.qty > 0)
    if scope.vendors:
        query = query.where(po.vendor_id.in_(scope.vendors))

    # Rank only events that had occurred at the request instant, before testing status.
    task = TaskVersion
    versions = select(task, func.row_number().over(
        partition_by=task.task_id, order_by=task.updated_at.desc(),
    ).label("position")).where(task.updated_at <= now)
    if task_id:
        versions = versions.where(task.task_id == task_id)
    ranked = versions.subquery()
    latest = aliased(task, ranked)
    query = query.add_columns(latest).join(
        latest,
        (latest.rsc_number_article_id__po_id == po.rsc_number_article_id__po_id)
        & (ranked.c.position == 1),
        isouter=not officer and not require_task and task_id is None,
    )
    if task_id:
        query = query.where(latest.task_id == task_id)
    if officer:
        query = query.where(
            latest.officer_user_id == user_id,
            latest.status.in_(("Assigned", "In Progress")),
            latest.article_id == po.article_id, latest.rsc_number == po.rsc_number, latest.po_id == po.po_id,
        )
        yield from session.execute(query)
        return
    # Each PO balance contributes once even if two task IDs reference the same line.
    seen = set()
    for line, article, vendor, current in session.execute(
        query.order_by(latest.updated_at.desc(), latest.task_id)
    ):
        if line.rsc_number_article_id__po_id not in seen:
            seen.add(line.rsc_number_article_id__po_id)
            yield line, article, vendor, current


def lock_lines(session: Session, user: str, today: date, task_ids: list[str]) -> None:
    """Serialize writers on the stable PO rows, always in the same order."""
    po = PurchaseOrder
    keys = select(TaskVersion.rsc_number_article_id__po_id).where(TaskVersion.task_id.in_(task_ids))
    query = inventory_query(user, today, Scope()).with_only_columns(
        po.rsc_number_article_id__po_id, maintain_column_froms=True,
    ).where(po.rsc_number_article_id__po_id.in_(keys))
    session.execute(query.order_by(po.rsc_number_article_id__po_id).with_for_update(of=po)).all()


def has_later_version(session: Session, task_id: str, timestamp: datetime) -> bool:
    query = select(TaskVersion.task_id).where(
        TaskVersion.task_id == task_id, TaskVersion.updated_at > timestamp,
    )
    return bool(session.scalar(select(query.exists())))


def officer_mappings() -> Select:
    return (
        select(ICTUser)
        .join(RoleScreen, RoleScreen.role_id == ICTUser.role_id)
        .join(UserCategory, UserCategory.user_id == ICTUser.user_id)
        .join(UserRSC, UserRSC.user_id == ICTUser.user_id)
        .where(
            RoleScreen.role_name.in_(("QC Officer", "IC Officer")),
            UserCategory.is_active.is_(True),
        )
    )


def mapped_officers(session: Session, po: PurchaseOrder) -> list[ICTUser]:
    query = (
        officer_mappings()
        .join(Article, Article.category_id == UserCategory.category_id)
        .where(Article.article_id == po.article_id, UserRSC.rsc_number == po.rsc_number)
    )
    return list(session.scalars(query).unique())
