from datetime import date

from sqlalchemy import Select, case, func, select
from sqlalchemy.orm import Session

from app.models import ICTUser, ReallocationRequest, RoleScreen, UserCategory, UserMaster, UserRSC
from app.schemas.auth import CurrentUser


def credentials(session: Session, email: str) -> tuple[str, str] | None:
    rows = session.execute(select(UserMaster.user_id, UserMaster.password_hash).where(
        func.lower(UserMaster.email) == email.strip().lower()
    ).limit(2)).all()
    return (rows[0].user_id, rows[0].password_hash) if len(rows) == 1 else None


def membership(session: Session, user_id: str) -> CurrentUser | None:
    rows = session.execute(
        select(ICTUser.role_id, ICTUser.category_id, RoleScreen.role_name, RoleScreen.screen_no)
        .join(RoleScreen, RoleScreen.role_id == ICTUser.role_id)
        .where(ICTUser.user_id == user_id)
    ).all()
    if not rows or len({row.role_name for row in rows}) != 1:
        return None
    first = rows[0]
    return CurrentUser(user_id=user_id, role_id=first.role_id, role=first.role_name,
                       permanent_category_id=first.category_id, screens=frozenset(row.screen_no for row in rows))


def permitted_categories(user_id: str, today: date) -> Select:
    request = ReallocationRequest
    approvals = select(request.request_id).where(
        request.requester_user_id == user_id,
        request.category_id == UserCategory.category_id,
        request.action_status == "Approved",
    )
    current = approvals.where(request.from_date <= today, request.till_date >= today)
    buyer = select(RoleScreen.role_id).where(RoleScreen.role_name == "Buyer")
    temporary = ICTUser.role_id.in_(buyer) & UserCategory.category_id.is_distinct_from(
        ICTUser.category_id
    )
    return (
        select(UserCategory.category_id)
        .join(ICTUser, ICTUser.user_id == UserCategory.user_id)
        .where(
            UserCategory.user_id == user_id,
            # A future approval can start or expire between mapping reconciliations.
            case((temporary, current.exists()), else_=UserCategory.is_active).is_(True),
        )
    )


def assigned_rscs(user_id: str) -> Select:
    return select(UserRSC.rsc_number).where(UserRSC.user_id == user_id)


def assigned_locations(session: Session, user_id: str) -> list[tuple[str, str]]:
    query = assigned_rscs(user_id).add_columns(UserRSC.region).order_by(UserRSC.rsc_number)
    return [(rsc, region) for rsc, region in session.execute(query)]
