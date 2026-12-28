from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Category, ICTUser, ReallocationRequest, RoleScreen, UserCategory, UserMaster, UserRSC,
)
from app.schemas.reallocation import Filters


def contact(platform: Session, user_id: str) -> tuple[str, str] | None:
    row = platform.execute(
        select(UserMaster.user_name, UserMaster.email).where(UserMaster.user_id == user_id)
    ).one_or_none()
    return (row.user_name, row.email) if row else None


def roles(session: Session, user_id: str) -> set[str]:
    return set(session.scalars(
        select(RoleScreen.role_name).join(ICTUser, ICTUser.role_id == RoleScreen.role_id)
        .where(ICTUser.user_id == user_id)
    ))


def request_categories(session: Session, requester: ICTUser) -> dict[str, str]:
    query = select(Category.category_id, Category.category_name).order_by(Category.category_name)
    if requester.category_id is not None:
        query = query.where(Category.category_id != requester.category_id)
    return dict(session.execute(query).all())


def permanent_owners(session: Session, category_id: str, rscs: set[str]) -> dict[str, set[str]]:
    query = (
        select(ICTUser.user_id, UserRSC.rsc_number)
        .join_from(ICTUser, UserRSC, UserRSC.user_id == ICTUser.user_id)
        .join(RoleScreen, RoleScreen.role_id == ICTUser.role_id)
        .where(RoleScreen.role_name == "Buyer", ICTUser.category_id == category_id,
               UserRSC.rsc_number.in_(rscs))
    )
    owners: dict[str, set[str]] = {}
    for user_id, rsc in session.execute(query):
        owners.setdefault(user_id, set()).add(rsc)
    return owners


def overlaps(session: Session, user_id: str, category: str, start: date, end: date) -> bool:
    request = ReallocationRequest
    return session.scalar(select(request.request_id).where(
        request.requester_user_id == user_id, request.category_id == category,
        request.action_status.in_(("Pending", "Approved")),
        request.from_date <= end, request.till_date >= start,
    ).limit(1)) is not None


def reconcile_mappings(session: Session, buyer: ICTUser, today: date) -> None:
    request = ReallocationRequest
    approvals = session.execute(select(request.category_id, request.from_date).where(
        request.requester_user_id == buyer.user_id, request.action_status == "Approved",
        request.till_date >= today,
    ))
    grants: dict[str, bool] = {}
    for category_id, start in approvals:
        if category_id != buyer.category_id:
            grants[category_id] = start <= today or grants.get(category_id, False)
    requested = select(request.category_id).where(request.requester_user_id == buyer.user_id)
    mappings = session.scalars(
        select(UserCategory).where(
            UserCategory.user_id == buyer.user_id, UserCategory.category_id.in_(requested),
        ).with_for_update().execution_options(populate_existing=True)
    )
    for mapping in mappings:
        if mapping.category_id != buyer.category_id:
            mapping.is_active = grants.pop(mapping.category_id, False)
    for category_id, active in grants.items():
        session.add(UserCategory(user_id=buyer.user_id, category_id=category_id, is_active=active))


def requests(session: Session, filters: Filters) -> list[tuple[ReallocationRequest, str]]:
    request = ReallocationRequest
    query = select(request, Category.category_name).join(
        Category, Category.category_id == request.category_id
    )
    if filters.category:
        query = query.where(request.category_id.in_(filters.category))
    if filters.status:
        query = query.where(request.action_status.in_(filters.status))
    if filters.region:
        query = query.where(request.requester_user_id.in_(
            select(UserRSC.user_id).where(UserRSC.region.in_(filters.region))
        ))
    rows = session.execute(query.order_by(
        (request.action_status == "Pending").desc(), request.requested_at.desc(), request.request_id,
    ))
    return [(request, name) for request, name in rows]


def requester_regions(session: Session, users: set[str]) -> dict[str, list[str]]:
    regions: dict[str, list[str]] = {}
    query = select(UserRSC.user_id, UserRSC.region).where(
        UserRSC.user_id.in_(users)
    ).distinct().order_by(UserRSC.region)
    for user_id, region in session.execute(query):
        regions.setdefault(user_id, []).append(region)
    return regions
