from datetime import date
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.features import reallocation as service
from app.features.access import AccessDenied
from app.models import ReallocationRequest, UserCategory, UserRSC
from app.repositories.buyer import categories
from app.schemas.reallocation import Filters, NewRequest, Review
from tests.fixtures.reallocation import DAY, NOW, TODAY, ReallocationFixture


def test_profiles_and_null_categories(allocation: ReallocationFixture) -> None:
    allocation.db.add_all([
        UserRSC(user_id="qc", rsc_number="1", region="West"),
        UserRSC(user_id="qc", rsc_number="2", region="East"),
        UserRSC(user_id="qc", rsc_number="3", region="East"),
        UserRSC(user_id="ic", rsc_number="4", region="North"),
    ])
    regions = {"buyer": ["East"], "qc": ["East", "West"], "ic": ["North"]}
    for user, role in allocation.roles.items():
        allocation.db.info["subject"] = user
        profile = service.profile(allocation.db, allocation.platform, TODAY)
        assert (profile.name, profile.email, profile.role) == (role, user + "@example.com", role)
        assert profile.regions == regions.get(user, [])
        assert list(profile.categories) == {"buyer": ["Z"], "qc": ["A"]}.get(user, [])


def test_validation_and_overlap(allocation: ReallocationFixture) -> None:
    for changes in (
        {"reason": " "},
        {"reason": "x" * 201},
        {"till_date": TODAY - DAY},
        {"requester_user_id": "other"},
    ):
        with pytest.raises(ValidationError):
            NewRequest.model_validate(allocation.form.model_dump() | changes)
    for category in ("Z", "missing"):
        with pytest.raises(service.Conflict):
            allocation.submit(allocation.form.model_copy(update={"category_id": category}))
    key = allocation.submit()
    with pytest.raises(service.Conflict):
        allocation.submit()
    allocation.decide(key, "Approved")
    with pytest.raises(service.Conflict):
        allocation.submit(allocation.form.model_copy(update={"from_date": TODAY + 2 * DAY}))


def test_future_approval_inclusive_access_and_expiry(allocation: ReallocationFixture) -> None:
    key = allocation.submit(allocation.form.model_copy(update={"from_date": TODAY + DAY}))
    allocation.decide(key, "Approved")
    assert not allocation.db.get(UserCategory, ("buyer", "A")).is_active
    assert list(categories(allocation.db, "buyer", TODAY)) == ["Z"]
    assert list(categories(allocation.db, "buyer", TODAY + DAY)) == ["Z", "A"]
    service.reconcile_access(allocation.db, "buyer", TODAY + DAY)
    assert allocation.db.get(UserCategory, ("buyer", "A")).is_active
    allocation.db.info["subject"] = "buyer"
    assert service.profile(allocation.db, allocation.platform, TODAY + DAY).rscs == ["1"]
    assert list(categories(allocation.db, "buyer", TODAY + 2 * DAY)) == ["Z", "A"]
    assert list(categories(allocation.db, "buyer", TODAY + 3 * DAY)) == ["Z"]
    service.reconcile_access(allocation.db, "buyer", TODAY + 3 * DAY)
    assert not allocation.db.get(UserCategory, ("buyer", "A")).is_active


def test_decisions_and_stale_flags(allocation: ReallocationFixture) -> None:
    key = allocation.submit()
    allocation.db.add(UserCategory(user_id="buyer", category_id="A", is_active=True))
    assert list(categories(allocation.db, "buyer", TODAY)) == ["Z"]
    allocation.db.commit()
    assert allocation.decide(key, "Rejected").action_status == "Declined"
    with pytest.raises(service.Conflict):
        allocation.decide(key, "Approved")
    allocation.decide(key, "Approved", "Rejected")
    with pytest.raises(service.Conflict):
        allocation.decide(key, "Declined", "Approved", NOW + 3 * DAY)
    allocation.decide(key, "Rejected", "Approved", NOW + 2 * DAY)
    assert list(categories(allocation.db, "buyer", TODAY + 2 * DAY)) == ["Z"]
    allocation.db.rollback()
    allocation.decide(key, "Approved", "Rejected", NOW + 2 * DAY)
    assert list(categories(allocation.db, "buyer", TODAY + 2 * DAY)) == ["Z", "A"]
    assert (
        len(
            list(allocation.db.scalars(select(UserCategory).where(UserCategory.user_id == "buyer")))
        )
        == 2
    )


def test_dairy_decision_window() -> None:
    start = date(2026, 12, 25)
    request = ReallocationRequest(
        requester_user_id="BUY007", category_id="Dairy", from_date=start, till_date=start + DAY
    )
    for status in ("Approved", "Declined"):
        request.action_status = status
        assert service.can_review(request, start)
        assert service.can_review(request, start + DAY)
        assert not service.can_review(request, start + 2 * DAY)
        with patch.object(service.inventory_rules.reallocation, "inclusive", False):
            assert not service.can_review(request, start + DAY)


def test_other_approved_grant_survives_reversal(allocation: ReallocationFixture) -> None:
    key = allocation.submit()
    allocation.decide(key, "Approved")
    allocation.db.add(
        ReallocationRequest(
            request_id="legacy",
            requester_user_id="buyer",
            category_id="A",
            from_date=TODAY,
            till_date=TODAY,
            action_status="Approved",
        )
    )
    allocation.db.commit()
    allocation.decide(key, "Declined", "Approved")
    assert allocation.db.get(UserCategory, ("buyer", "A")).is_active


def test_admin_listing_filters(allocation: ReallocationFixture) -> None:
    key = allocation.submit()
    allocation.decide(key, "Rejected")
    pending = allocation.submit()
    allocation.db.info["subject"] = "admin"
    assert service.listing(allocation.db, Filters(), TODAY)[0].request_id == pending
    filters = Filters(category=["A"], region=["East"], status=["Rejected"])
    rows = service.listing(allocation.db, filters, TODAY)
    assert [(r.request_id, r.comment, r.responsible_user_id) for r in rows] == [
        (key, "Coverage", "owner")
    ]
    assert not service.listing(allocation.db, Filters(region=["West"]), TODAY)


def test_unauthorized_and_rollback(allocation: ReallocationFixture) -> None:
    key = allocation.submit()
    with pytest.raises(AccessDenied):
        service.listing(allocation.db, Filters(), TODAY)
    allocation.db.rollback()
    with pytest.raises(AccessDenied):
        service.review(
            allocation.db, key, Review(expected_status="Pending", decision="Approved"), NOW
        )
    allocation.db.info["subject"] = "admin"
    with pytest.raises(AccessDenied):
        service.submit(allocation.db, allocation.platform, allocation.form, NOW)
    with patch.object(service.repo, "reconcile_mappings", side_effect=RuntimeError):
        with pytest.raises(RuntimeError):
            allocation.decide(key, "Approved")
    assert allocation.db.get(ReallocationRequest, key).action_status == "Pending"
    assert allocation.db.get(UserCategory, ("buyer", "A")) is None
