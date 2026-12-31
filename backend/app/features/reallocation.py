from datetime import date, datetime
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.inventory_config import inventory_rules
from app.features.access import AccessDenied, buyer_id, current_user, require_screen
from app.schemas.auth import Screen
from app.models import ICTUser, ReallocationRequest
from app.repositories import buyer, reallocation as repo
from app.repositories.access import assigned_locations, assigned_rscs
from app.schemas.reallocation import (
    Filters, NewRequest, Owner, Profile, RequestRow, RequestStatus, Review, Status,
)


class Conflict(Exception):
    pass


def profile(session: Session, platform: Session, today: date) -> Profile:
    user = current_user(session)
    user_id = user.user_id
    contact = repo.contact(platform, user_id)
    if not contact:
        raise AccessDenied
    locations = assigned_locations(session, user_id)
    return Profile(
        user_id=user_id, name=contact[0], email=contact[1], role=user.role,
        categories=buyer.categories(session, user_id, today),
        rscs=[rsc for rsc, _ in locations],
        regions=sorted({region for _, region in locations if region}),
    )


def categories(session: Session) -> dict[str, str]:
    return repo.request_categories(session, session.get(ICTUser, buyer_id(session)))


def owner(session: Session, platform: Session, requester: ICTUser, category_id: str) -> Owner:
    if category_id not in repo.request_categories(session, requester):
        raise Conflict("Category unavailable for reallocation")
    rscs = set(session.scalars(assigned_rscs(requester.user_id)))
    owners = repo.permanent_owners(session, category_id, rscs)
    if len(owners) != 1 or next(iter(owners.values())) != rscs:
        raise Conflict("A single permanent Buyer must cover all assigned RSCs")
    user_id = next(iter(owners))
    contact = repo.contact(platform, user_id)
    if not contact:
        raise Conflict("Allocated Buyer profile unavailable")
    return Owner(user_id=user_id, name=contact[0])


def lookup(session: Session, platform: Session, category_id: str) -> Owner:
    return owner(session, platform, session.get(ICTUser, buyer_id(session)), category_id)


def status(request: ReallocationRequest) -> RequestStatus:
    return RequestStatus(
        request_id=request.request_id, action_status=request.action_status,
        status_label="Rejected" if request.action_status == "Declined" else request.action_status,
    )


def submit(session: Session, platform: Session, form: NewRequest, now: datetime) -> RequestStatus:
    with session.begin():
        user_id = buyer_id(session)
        # Serialize the overlap check even when the first request has no row to lock.
        requester = session.get(ICTUser, user_id, with_for_update=True)
        allocated = owner(session, platform, requester, form.category_id)
        if form.till_date < now.date():
            raise Conflict("The requested period has already ended")
        if repo.overlaps(session, user_id, form.category_id, form.from_date, form.till_date):
            raise Conflict("An open or approved request overlaps these dates")
        request = ReallocationRequest(
            request_id=str(uuid4()), requester_user_id=user_id,
            responsible_user_id=allocated.user_id, category_id=form.category_id,
            from_date=form.from_date, till_date=form.till_date, comments=form.reason,
            action_status="Pending", requested_at=now,
        )
        session.add(request)
        return status(request)


def require_admin(session: Session) -> None:
    if require_screen(session, Screen.ADMIN).role != "Admin":
        raise AccessDenied


def can_review(request: ReallocationRequest, today: date) -> bool:
    if request.action_status == "Pending":
        return True
    rules = inventory_rules.reallocation
    if request.action_status not in rules.editable_statuses:
        return False
    return today <= request.till_date if rules.inclusive else today < request.till_date


def stored_status(value: Status) -> Status:
    return "Declined" if value == "Rejected" else value


def listing(session: Session, filters: Filters, today: date) -> list[RequestRow]:
    require_admin(session)
    statuses = [stored_status(value) for value in filters.status]
    rows = repo.requests(session, filters.model_copy(update={"status": statuses}))
    regions = repo.requester_regions(session, {row.requester_user_id for row, _ in rows})
    return [
        RequestRow(
            **status(row).model_dump(), requester_user_id=row.requester_user_id,
            responsible_user_id=row.responsible_user_id, category_id=row.category_id,
            category=category, regions=regions.get(row.requester_user_id, []),
            from_date=row.from_date, till_date=row.till_date, comment=row.comments,
            can_review=can_review(row, today),
        )
        for row, category in rows
    ]


def reconcile_access(session: Session, user_id: str, today: date) -> None:
    """Reconcile one Buyer's mappings inside the caller's transaction."""
    requester = session.get(ICTUser, user_id, with_for_update=True, populate_existing=True)
    if not requester or repo.roles(session, user_id) != {"Buyer"}:
        raise Conflict("Requester is no longer a Buyer")
    repo.reconcile_mappings(session, requester, today)


def review(session: Session, request_id: str, form: Review, now: datetime) -> RequestStatus:
    with session.begin():
        require_admin(session)
        request = session.get(
            ReallocationRequest, request_id, with_for_update=True, populate_existing=True,
        )
        if request is None:
            raise LookupError
        decision = stored_status(form.decision)
        if request.action_status != stored_status(form.expected_status):
            raise Conflict("Request status changed. Refresh before reviewing")
        if decision == request.action_status or not can_review(request, now.date()):
            raise Conflict("Decision cannot be changed")
        request.action_status = decision
        request.reviewed_at = now
        session.flush()
        reconcile_access(session, request.requester_user_id, now.date())
        return status(request)
