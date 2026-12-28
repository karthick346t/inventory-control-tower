from datetime import date, datetime
from typing import Any

from sqlalchemy import Label, SQLColumnExpression, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from app.models import Article, LeadershipSnapshot, PurchaseOrder, TaskVersion, VendorPerformance
from app.repositories.completed_tasks import completion_events

type Snapshot = VendorPerformance | LeadershipSnapshot


def snapshot_rank(report_date: SQLColumnExpression, *keys: SQLColumnExpression) -> Label:
    """Rank cumulative snapshots within each filtered reporting group."""
    return func.row_number().over(
        partition_by=keys, order_by=report_date.desc(),
    ).label("snapshot_rank")


def previous_snapshots(session: Session, model: type[Snapshot], today: date) -> list[Snapshot]:
    if model is VendorPerformance:
        day = VendorPerformance.date
        group = (VendorPerformance.vendor_id, VendorPerformance.rsc_number)
    else:
        day = LeadershipSnapshot.report_date
        group = (LeadershipSnapshot.rsc_number, LeadershipSnapshot.category_id)
    # Today's partial result must never become the baseline for its own rerun.
    ranked = select(model, snapshot_rank(day, *group)).where(
        day >= today.replace(day=1), day < today
    ).subquery()
    return list(session.scalars(select(aliased(model, ranked)).where(ranked.c.snapshot_rank == 1)))


def inventory(session: Session, today: date) -> list[tuple[PurchaseOrder, str]]:
    query = (
        select(PurchaseOrder, Article.category_id)
        .join(Article, Article.article_id == PurchaseOrder.article_id)
        .where(PurchaseOrder.po_date_received <= today, PurchaseOrder.qty > 0)
    )
    return [(po, category) for po, category in session.execute(query)]


def receipts(session: Session, today: date) -> list[PurchaseOrder]:
    return list(session.scalars(select(PurchaseOrder).where(
        PurchaseOrder.po_date_received.between(today.replace(day=1), today)
    )))


def completions(session: Session, cutoff: datetime) -> list[tuple[TaskVersion, PurchaseOrder, str, datetime]]:
    """Keep final completed values and the true completion instant together."""
    start = cutoff.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    events = completion_events(None, cutoff).subquery()
    task, po = TaskVersion, PurchaseOrder
    query = (
        select(task, po, Article.category_id, events.c.completed_at)
        .join_from(task, events, (task.task_id == events.c.task_id) & (task.updated_at == events.c.latest_at))
        .join_from(task, po, task.rsc_number_article_id__po_id == po.rsc_number_article_id__po_id)
        .join(Article, Article.article_id == po.article_id)
        .where(events.c.completed_at >= start, po.po_date_received <= cutoff.date())
    )
    return [(version, line, category, at) for version, line, category, at in session.execute(query)]


def upsert(session: Session, model: type[Snapshot], rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    table = model.__table__
    statement = insert(table)
    session.execute(statement.on_conflict_do_update(
        index_elements=list(table.primary_key.columns),
        set_={column.name: statement.excluded[column.name]
              for column in table.columns if not column.primary_key},
    ), rows)
