from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest

from app.core.inventory_config import inventory_rules
from app.features.access import AccessDenied
from app.features.completed_tasks import list_tasks, view_task
from app.models import Article, ReallocationRequest, UserCategory, UserRSC
from app.schemas.completed_tasks import TaskFilters
from tests.fixtures.completed_tasks import TODAY, ZONE, CompletedTasksFixture


def test_latest_status_and_completion_event(completed: CompletedTasksFixture) -> None:
    completed.version("a", day=-2)
    completed.version("a", cost="100")
    completed.version("b", day=-1)
    completed.version("b", status="In Progress")
    completed.version("c", alert_type="Low")
    page = list_tasks(completed.session, TaskFilters(), TODAY, ZONE)
    assert page.total == 1
    assert page.records[0].task_id == "a"
    assert page.records[0].completed_date == TODAY - timedelta(days=2)
    assert page.records[0].value_recovered == Decimal("9.00")
    assert view_task(completed.session, "c", TODAY, ZONE) is None


def test_future_versions_excluded_for_buyer_and_officers(completed: CompletedTasksFixture) -> None:
    cutoff = datetime(2026, 12, 15, 15)
    for officer in ("qc", "ic"):
        completed.version(officer, officer_user_id=officer)
        completed.version(officer, day=1, status="In Progress", officer_user_id=officer)
        completed.version("future-" + officer, day=1, officer_user_id=officer)
    for user, total in (("buyer", 2), ("qc", 1), ("ic", 1)):
        completed.session.info["subject"] = user
        page = list_tasks(completed.session, TaskFilters(), TODAY, ZONE, cutoff)
        assert page.total == total
        assert view_task(completed.session, "future-qc", TODAY, ZONE, cutoff=cutoff) is None


def test_inclusive_defaults_follow_business_date(completed: CompletedTasksFixture) -> None:
    instant = datetime(2026, 12, 31, 18, 30, tzinfo=UTC).astimezone(ZONE)
    page = list_tasks(completed.session, TaskFilters(), instant.date(), ZONE, instant)
    assert (page.default_from_date, page.default_to_date) == (date(2026, 12, 3), date(2027, 1, 1))
    completed.version("today")
    completed.version("older", day=-1)
    with patch.object(inventory_rules.reporting_defaults, "completed_task_days", 1):
        assert completed.ids() == ["today"]
        manual = list_tasks(completed.session, TaskFilters(to_date=TODAY), TODAY, ZONE)
        assert manual.total == 2
        assert (manual.default_from_date, manual.default_to_date) == (TODAY, TODAY)


def test_filters_and_calendar_boundaries(completed: CompletedTasksFixture) -> None:
    start = TODAY - timedelta(days=29)
    completed.version("a", day=-29, hour=0)
    completed.version("b", hour=23, article_id="B20", action="Dump", alert_type="Medium")
    completed.version("c", day=-30)
    assert completed.ids() == ["b", "a"]
    assert completed.ids(from_date=TODAY) == ["b"]
    assert completed.ids(to_date=start) == ["a", "c"]
    assert completed.ids(article_search="a10") == ["a"]
    assert completed.ids(article_search="PEa") == ["b"]
    assert completed.ids(article_search="%") == []
    assert completed.ids(action_types=["Dump"]) == ["b"]
    assert completed.ids(alert_types=["High"]) == ["a"]
    assert completed.ids(
        from_date=start,
        to_date=TODAY,
        alert_types=["Medium", "High"],
        action_types=["Dump", "Donate"],
        article_search="b20",
    ) == ["b"]


def test_article_id_typo_and_relevance_across_pages(completed: CompletedTasksFixture) -> None:
    completed.session.add_all(
        [
            Article(article_id="ART012", article_description="Apple Juice", category_id="fruit"),
            Article(article_id="ART030", article_description="Apples", category_id="fruit"),
        ]
    )
    completed.version("first", hour=9)
    completed.version("partial", hour=10, article_id="ART012")
    completed.version("other", hour=11, article_id="ART030")
    assert completed.ids(article_search="art021") == ["partial"]
    assert completed.ids(article_search="apple", page=1, page_size=1) == ["first"]
    assert completed.ids(article_search="apple", page=2, page_size=1) == ["other"]


def test_article_typo_respects_filters_and_scope(completed: CompletedTasksFixture) -> None:
    completed.version("visible")
    completed.version("unrelated", article_id="B20")
    completed.version("outside", rsc_number="outside")
    for term in ("ApPle", "appl", "appel", "aple", "applle", "applx"):
        assert completed.ids(article_search=term) == ["visible"]
    assert completed.ids(article_search="apxzz") == []
    assert completed.ids(article_search="appel", rscs=["west"]) == []


def test_numeric_sort_before_paging(completed: CompletedTasksFixture) -> None:
    for key, price in (("a", "9"), ("b", "100"), ("c", "9")):
        completed.version(key, cost=price)
    assert completed.ids(sort_by="value_recovered") == ["b", "a", "c"]
    assert completed.ids(sort_by="value_recovered", sort_order="asc") == ["a", "c", "b"]
    assert completed.ids(sort_by="value_recovered", page_size=1, page=2) == ["a"]
    empty = list_tasks(completed.session, TaskFilters(page=8, page_size=1), TODAY, ZONE)
    assert (empty.total, empty.records) == (3, [])


def test_financial_outcomes(completed: CompletedTasksFixture) -> None:
    for index, (action, day, recovered, loss) in enumerate(
        [
            ("Markdown", 0, "7.50", "2.50"),
            ("Vendor Return", 0, "10.00", "0.00"),
            ("Donate", 0, "0.00", "10.00"),
            ("Dump", 0, "0.00", "10.00"),
            ("Markdown", 1, "0.00", "10.00"),
            ("Vendor Return", 1, "0.00", "10.00"),
        ]
    ):
        completed.version(str(index), action=action, day=day, cost="10", action_details=25)
        outcome = view_task(completed.session, str(index), TODAY, ZONE).financial_outcome
        assert (str(outcome.value_recovered), str(outcome.shrink)) == (recovered, loss)
    completed.version("half", action="Markdown", cost="1.01", action_details=50)
    result = view_task(completed.session, "half", TODAY, ZONE)
    assert result.financial_outcome.value_recovered == Decimal("0.51")


def test_rsc_options_and_filtering_before_pagination(completed: CompletedTasksFixture) -> None:
    completed.session.add(UserRSC(user_id="buyer", rsc_number="west"))
    completed.version("a")
    completed.version("b", rsc_number="west")
    completed.version("c", rsc_number="west", alert_type="Medium")
    completed.version("d", rsc_number="outside")
    page = list_tasks(completed.session, TaskFilters(rscs=["west"], page_size=1), TODAY, ZONE)
    assert page.rsc_options == ["east", "west"]
    assert (page.total, page.records[0].task_id) == (2, "b")
    assert completed.ids(rscs=["east", "west"], alert_types=["High"]) == ["a", "b"]
    assert completed.ids(rscs=["west"], alert_types=["Medium"]) == ["c"]
    assert completed.ids(rscs=["outside"]) == []
    assert completed.ids(rscs=[]) == ["a", "b", "c"]


def test_officer_rsc_options_do_not_expand_with_filters(completed: CompletedTasksFixture) -> None:
    completed.version("a", rsc_number="west")
    for officer in ("qc", "ic"):
        completed.session.info["subject"] = officer
        page = list_tasks(completed.session, TaskFilters(rscs=["west"]), TODAY, ZONE)
        assert page.rsc_options == ["east"]
        assert page.total == 0


def test_scope_and_missing_identity(completed: CompletedTasksFixture) -> None:
    completed.version("a")
    completed.version("b", officer_user_id="ic")
    completed.version("c", article_id="X")
    completed.version("d", rsc_number="west")
    assert completed.ids() == ["a", "b"]
    completed.session.info["subject"] = "ic"
    assert completed.ids() == ["b"]
    assert view_task(completed.session, "a", TODAY, ZONE) is None
    completed.session.info["subject"] = "qc"
    assert completed.ids() == ["a"]
    completed.session.info["subject"] = "unknown"
    with pytest.raises(AccessDenied):
        completed.ids()
    completed.session.info.pop("subject")
    with pytest.raises(AccessDenied):
        completed.ids()


def test_temporary_category_requires_current_coverage(completed: CompletedTasksFixture) -> None:
    completed.version("covered", article_id="X")
    completed.session.add(UserCategory(user_id="buyer", category_id="other", is_active=True))
    completed.session.add(
        ReallocationRequest(
            request_id="expired",
            requester_user_id="buyer",
            category_id="other",
            from_date=TODAY - timedelta(days=5),
            till_date=TODAY - timedelta(days=1),
            action_status="Approved",
        )
    )
    assert completed.ids() == []
    completed.session.add(
        ReallocationRequest(
            request_id="active",
            requester_user_id="buyer",
            category_id="other",
            from_date=TODAY,
            till_date=TODAY,
            action_status="Approved",
        )
    )
    assert completed.ids() == ["covered"]


def test_unresolved_financial_inputs(completed: CompletedTasksFixture) -> None:
    completed.version("missing", action="Markdown", action_details=None)
    outcome = view_task(completed.session, "missing", TODAY, ZONE).financial_outcome
    assert outcome.value_recovered is None
    assert outcome.shrink is None


def test_revised_completion_and_officer_comment(completed: CompletedTasksFixture) -> None:
    completed.version("a", hour=6, status="Assigned", executed_user_id="buyer")
    completed.version("a", hour=7, status="Assigned", comment="Awaiting revision")
    completed.version("a", hour=8, status="Assigned", action="Dump", executed_user_id="buyer")
    completed.version("a", hour=9, status="In Progress", action="Dump")
    completed.version("a", action="Dump")
    detail = view_task(completed.session, "a", TODAY, ZONE)
    assert detail.action_history[-2].attribution == "recorded"
    assert detail.financial_outcome.action_type == "Dump"
    assert detail.financial_outcome.value_recovered == 0
    assert detail.financial_outcome.shrink == 9


def test_history_and_attribution(completed: CompletedTasksFixture) -> None:
    completed.version("a", hour=6, status="Pending")
    completed.version("a", hour=7, status="Assigned", executed_user_id=None)
    completed.version("a", hour=8, status="In Progress", comment="first")
    completed.version(
        "a",
        hour=9,
        status="In Progress",
        executed_user_id="buyer",
        action="Markdown",
        action_details=25,
        comment="second",
        due_date=TODAY + timedelta(days=1),
    )
    completed.version("a", executed_user_id="buyer")
    detail = view_task(completed.session, "a", TODAY, ZONE)
    assert detail.product.quantity == 4
    assert detail.location_and_vendor.vendor_name == "Vendor"
    events = detail.action_history
    assert [e.status for e in events] == ["Completed", "In Progress", "In Progress", "Assigned"]
    assert [e.attribution for e in events] == ["invalid", "recorded", "recorded", "missing"]
    assert events[0].user_name is None
    assert events[-1].user_name is None
    assert events[1].role_name == "Buyer"
    assert events[1].comment == "second"
    assert events[1].changed_fields == ["due_date", "action_type", "markdown_percentage"]
