from collections import defaultdict
from datetime import date

from sqlalchemy import Row, Select, select, text
from sqlalchemy.orm import Session

from app.models import Article, ICTUser, PurchaseOrder, RoleScreen, TaskVersion, UserRSC
from app.repositories.access import assigned_rscs, permitted_categories


def lock_generation(session: Session) -> None:
    # Serialize ID allocation across concurrent manual or scheduled runs.
    if session.get_bind().dialect.name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(hashtext('sobeys.pending_tasks'))"))


def inventory(session: Session, today: date) -> list[Row]:
    po = PurchaseOrder
    query = (
        select(po, Article.category_id)
        .join(Article, Article.article_id == po.article_id)
        .where(po.po_date_received <= today, po.qty > 0)
        .order_by(po.rsc_number_article_id__po_id)
        .with_for_update(of=po)
        .execution_options(populate_existing=True)
    )
    return list(session.execute(query))


def history(session: Session) -> list[TaskVersion]:
    task = TaskVersion
    return list(session.scalars(select(task).order_by(task.updated_at.desc())))


def permanent_buyers() -> Select:
    return (
        select(ICTUser.category_id, UserRSC.rsc_number, ICTUser.user_id)
        .join_from(ICTUser, UserRSC, UserRSC.user_id == ICTUser.user_id)
        .where(
            ICTUser.role_id.in_(select(RoleScreen.role_id).where(RoleScreen.role_name == "Buyer")),
            ICTUser.category_id.is_not(None),
        )
    )


def permanent_buyer_routes(session: Session) -> dict[tuple[str, str, str], set[str]]:
    routes = defaultdict(set)
    for category, rsc, user in session.execute(permanent_buyers()):
        routes[category, rsc, "buyer"].add(user)
    return routes


def routing(session: Session, today: date) -> dict[tuple[str, str, str], set[str]]:
    routes = permanent_buyer_routes(session)
    officers = select(ICTUser.user_id).where(ICTUser.role_id.in_(
        select(RoleScreen.role_id).where(RoleScreen.role_name.in_(("QC Officer", "IC Officer")))
    ))
    for user in session.scalars(officers):
        categories = session.scalars(permitted_categories(user, today)).all()
        for rsc in session.scalars(assigned_rscs(user)):
            for category in categories:
                routes[category, rsc, "officer"].add(user)
    return routes
