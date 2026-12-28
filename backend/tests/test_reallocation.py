import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.features import reallocation as service
from app.features.access import AccessDenied
from app.models import (
    Category, ICTUser, ReallocationRequest, RoleScreen, UserCategory, UserMaster, UserRSC,
)
from app.repositories.buyer import categories
from app.schemas.reallocation import Filters, NewRequest, Review

NOW = datetime(2026, 6, 1, tzinfo=timezone.utc)
TODAY = NOW.date()
DAY = timedelta(days=1)


def isolated_session(*models: type) -> Session:
    session = Session(create_engine("sqlite://"))
    connection = session.connection()
    connection.exec_driver_sql("ATTACH DATABASE ':memory:' AS sobeys")
    for model in models:
        table = model.__table__
        columns = ", ".join(f"{col.name} {col.type}" for col in table.columns)
        connection.exec_driver_sql(f"CREATE TABLE {table.fullname} ({columns})")
    return session


class ReallocationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = isolated_session(
            Category, ICTUser, UserCategory, UserRSC, RoleScreen, ReallocationRequest,
        )
        self.db.info["subject"] = "buyer"
        self.platform = isolated_session(UserMaster)
        self.addCleanup(self.db.close)
        self.addCleanup(self.platform.close)
        self.roles = {"buyer": "Buyer", "qc": "QC Officer", "ic": "IC Officer",
                      "dir": "Leadership", "admin": "Admin"}
        for number, (user, role) in enumerate(self.roles.items()):
            self.db.add(RoleScreen(role_id=number, role_name=role, screen_no="6" if role == "Admin" else "1"))
            self.db.add(ICTUser(user_id=user, role_id=number,
                                category_id="Z" if user == "buyer" else None))
            self.platform.add(UserMaster(user_id=user, user_name=role, email=user+"@example.com"))
        self.db.add_all([
            Category(category_id="Z", category_name="Zucchini"),
            Category(category_id="A", category_name="Apples"),
            Category(category_id="B", category_name="Bread"),
            UserCategory(user_id="buyer", category_id="Z", is_active=True),
            UserCategory(user_id="qc", category_id="A", is_active=True),
            ICTUser(user_id="owner", role_id=0, category_id="A"),
            ICTUser(user_id="other", role_id=0, category_id="B"),
            UserCategory(user_id="other", category_id="A", is_active=True),
            UserRSC(user_id="buyer", rsc_number="1", region="East"),
            UserRSC(user_id="owner", rsc_number="1", region="East"),
            UserRSC(user_id="owner", rsc_number="2", region="West"),
            UserRSC(user_id="other", rsc_number="1", region="East"),
        ])
        self.platform.add(UserMaster(user_id="owner", user_name="Allocated"))
        self.db.commit()
        self.platform.commit()
        self.form = NewRequest(category_id="A", from_date=TODAY, till_date=TODAY+2*DAY,
                               reason="Coverage")

    def submit(self, form: NewRequest | None = None) -> str:
        self.db.info["subject"] = "buyer"
        return service.submit(self.db, self.platform, form or self.form, NOW).request_id

    def decide(self, key: str, decision: str, expected: str = "Pending", now: datetime = NOW):
        self.db.info["subject"] = "admin"
        return service.review(self.db, key, Review(expected_status=expected, decision=decision), now)

    def test_profiles_and_null_categories(self) -> None:
        for user, role in self.roles.items():
            self.db.info["subject"] = user
            profile = service.profile(self.db, self.platform, TODAY)
            self.assertEqual((profile.name, profile.email, profile.role), (role, user+"@example.com", role))
            self.assertEqual(list(profile.categories), {"buyer": ["Z"], "qc": ["A"]}.get(user, []))

    def test_owner_requires_permanent_category_and_rsc(self) -> None:
        self.assertEqual(list(service.categories(self.db)), ["A", "B"])
        self.assertEqual(service.lookup(self.db, self.platform, "A").name, "Allocated")
        self.db.get(ICTUser, "other").category_id = "A"
        with self.assertRaises(service.Conflict):
            service.lookup(self.db, self.platform, "A")
        self.db.add(UserRSC(user_id="buyer", rsc_number="3", region="North"))
        self.db.get(ICTUser, "other").category_id = "B"
        with self.assertRaises(service.Conflict):
            service.lookup(self.db, self.platform, "A")

    def test_validation_and_overlap(self) -> None:
        for changes in ({"reason": " "}, {"reason": "x"*201}, {"till_date": TODAY-DAY},
                        {"requester_user_id": "other"}):
            with self.assertRaises(ValidationError):
                NewRequest.model_validate(self.form.model_dump() | changes)
        for category in ("Z", "missing"):
            with self.assertRaises(service.Conflict):
                self.submit(self.form.model_copy(update={"category_id": category}))
        key = self.submit()
        with self.assertRaises(service.Conflict):
            self.submit()
        self.decide(key, "Approved")
        with self.assertRaises(service.Conflict):
            self.submit(self.form.model_copy(update={"from_date": TODAY+2*DAY}))

    def test_future_approval_inclusive_access_and_expiry(self) -> None:
        key = self.submit(self.form.model_copy(update={"from_date": TODAY+DAY}))
        self.decide(key, "Approved")
        self.assertFalse(self.db.get(UserCategory, ("buyer", "A")).is_active)
        self.assertEqual(list(categories(self.db, "buyer", TODAY)), ["Z"])
        self.assertEqual(list(categories(self.db, "buyer", TODAY+DAY)), ["Z", "A"])
        service.reconcile_access(self.db, "buyer", TODAY+DAY)
        self.assertTrue(self.db.get(UserCategory, ("buyer", "A")).is_active)
        self.db.info["subject"] = "buyer"
        self.assertEqual(service.profile(self.db, self.platform, TODAY+DAY).rscs, ["1"])
        self.assertEqual(list(categories(self.db, "buyer", TODAY+2*DAY)), ["Z", "A"])
        self.assertEqual(list(categories(self.db, "buyer", TODAY+3*DAY)), ["Z"])
        service.reconcile_access(self.db, "buyer", TODAY+3*DAY)
        self.assertFalse(self.db.get(UserCategory, ("buyer", "A")).is_active)

    def test_decisions_and_stale_flags(self) -> None:
        key = self.submit()
        self.db.add(UserCategory(user_id="buyer", category_id="A", is_active=True))
        self.assertEqual(list(categories(self.db, "buyer", TODAY)), ["Z"])
        self.db.commit()
        self.assertEqual(self.decide(key, "Rejected").action_status, "Declined")
        with self.assertRaises(service.Conflict):
            self.decide(key, "Approved")
        self.decide(key, "Approved", "Rejected")
        with self.assertRaises(service.Conflict):
            self.decide(key, "Declined", "Approved", NOW+3*DAY)
        self.decide(key, "Rejected", "Approved", NOW+2*DAY)
        self.assertEqual(list(categories(self.db, "buyer", TODAY+2*DAY)), ["Z"])
        self.db.rollback()
        self.decide(key, "Approved", "Rejected", NOW+2*DAY)
        self.assertEqual(list(categories(self.db, "buyer", TODAY+2*DAY)), ["Z", "A"])
        self.assertEqual(len(list(self.db.scalars(select(UserCategory).where(
            UserCategory.user_id == "buyer")))), 2)

    def test_dairy_decision_window(self) -> None:
        start = date(2026, 12, 25)
        request = ReallocationRequest(requester_user_id="BUY007", category_id="Dairy",
                                      from_date=start, till_date=start + DAY)
        for status in ("Approved", "Declined"):
            request.action_status = status
            self.assertTrue(service.can_review(request, start))
            self.assertTrue(service.can_review(request, start + DAY))
            self.assertFalse(service.can_review(request, start + 2*DAY))
            with patch.object(service.inventory_rules.reallocation, "inclusive", False):
                self.assertFalse(service.can_review(request, start + DAY))

    def test_other_approved_grant_survives_reversal(self) -> None:
        key = self.submit()
        self.decide(key, "Approved")
        self.db.add(ReallocationRequest(request_id="legacy", requester_user_id="buyer",
                                        category_id="A", from_date=TODAY, till_date=TODAY,
                                        action_status="Approved"))
        self.db.commit()
        self.decide(key, "Declined", "Approved")
        self.assertTrue(self.db.get(UserCategory, ("buyer", "A")).is_active)

    def test_admin_listing_filters(self) -> None:
        key = self.submit()
        self.decide(key, "Rejected")
        pending = self.submit()
        self.db.info["subject"] = "admin"
        self.assertEqual(service.listing(self.db, Filters(), TODAY)[0].request_id, pending)
        filters = Filters(category=["A"], region=["East"], status=["Rejected"])
        rows = service.listing(self.db, filters, TODAY)
        self.assertEqual([(r.request_id, r.comment, r.responsible_user_id) for r in rows],
                         [(key, "Coverage", "owner")])
        self.assertFalse(service.listing(self.db, Filters(region=["West"]), TODAY))

    def test_unauthorized_and_rollback(self) -> None:
        key = self.submit()
        with self.assertRaises(AccessDenied):
            service.listing(self.db, Filters(), TODAY)
        self.db.rollback()
        with self.assertRaises(AccessDenied):
            service.review(self.db, key, Review(expected_status="Pending", decision="Approved"), NOW)
        self.db.info["subject"] = "admin"
        with self.assertRaises(AccessDenied):
            service.submit(self.db, self.platform, self.form, NOW)
        with patch.object(service.repo, "reconcile_mappings", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.decide(key, "Approved")
        self.assertEqual(self.db.get(ReallocationRequest, key).action_status, "Pending")
        self.assertIsNone(self.db.get(UserCategory, ("buyer", "A")))
