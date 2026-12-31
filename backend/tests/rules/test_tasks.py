from datetime import timedelta

import pytest

from app.rules.recovery import completion_outcome
from app.rules.tasks import due_dates, edited_version, eligible_actions
from tests.fixtures.inventory_rules import DAY, NOW, TODAY, receipt, task


def test_due_suggestions_equal_today_fall_back_to_last_day() -> None:
    for action in ("Markdown", "Vendor Return"):
        for days, expected in [(5, 3), (2, 2), (1, 1), (0, 0)]:
            dates = due_dates(action, TODAY, TODAY + days * DAY, TODAY + 10 * DAY)
            assert dates.earliest == TODAY
            assert dates.latest == TODAY + days * DAY
            assert dates.suggested == TODAY + expected * DAY
        with pytest.raises(ValueError):
            due_dates(action, TODAY, TODAY - DAY, TODAY + DAY)
    for days, expected in [(6, 3), (3, 2), (2, 1), (1, 0)]:
        dates = due_dates("Donate", TODAY, TODAY, TODAY + days * DAY)
        assert dates.suggested == TODAY + expected * DAY
        assert dates.latest == TODAY + (days - 1) * DAY
    with pytest.raises(ValueError):
        due_dates("Donate", TODAY, TODAY, TODAY)
    dump = due_dates("Dump", TODAY, TODAY, TODAY)
    assert (dump.suggested, dump.latest) == (TODAY + DAY, TODAY + 4 * DAY)


def test_eligibility_and_code_date_priority() -> None:
    po = receipt("line")
    assert eligible_actions(po, "Low", TODAY) == []
    assert eligible_actions(po, "High", TODAY - DAY) == []
    assert "Vendor Return" in eligible_actions(po, "High", TODAY)
    for flag in (False, None):
        po.vendor_return_allowed = flag
        assert "Vendor Return" not in eligible_actions(po, "High", TODAY)
    assert eligible_actions(po, "Medium", TODAY + DAY) == ["Donate", "Dump"]
    assert eligible_actions(po, "Medium", po.code_date) == ["Dump"]
    po.code_date = TODAY
    assert eligible_actions(po, "High", TODAY) == ["Dump"]
    po.qty = 0
    assert eligible_actions(po, "High", TODAY) == ["Dump"]


def test_valid_action_is_locked_but_due_dates_are_editable() -> None:
    current = task(action="Dump")
    po = receipt("line")
    edit = dict(actor_id="buyer", role="Buyer", today=TODAY, updated_at=NOW + timedelta(minutes=1))
    for days in (0, 4):
        version = edited_version(current, po, due_date=TODAY + days * DAY, comment="Update", **edit)
        assert version.due_date == TODAY + days * DAY
        assert version.status == "In Progress"
        assert version.executed_user_id == "buyer"
    for days in (-1, 5):
        with pytest.raises(ValueError):
            edited_version(current, po, due_date=TODAY + days * DAY, **edit)
    with pytest.raises(ValueError):
        edited_version(current, po, replacement="Donate", **edit)


def test_revision_and_officer_comments_do_not_mutate_history() -> None:
    po, current = receipt("line"), task()
    edit = dict(today=TODAY + DAY, updated_at=NOW + DAY)
    for status in ("Assigned", "In Progress"):
        current.status = status
        officer = dict(actor_id="qc", role="QC Officer", **edit)
        comment = edited_version(current, po, comment="Expired", **officer)
        assert (comment.status, comment.action_type) == (status, "Markdown")
        with pytest.raises(ValueError):
            edited_version(current, po, due_date=TODAY, **officer)
    buyer = dict(actor_id="buyer", role="Buyer", **edit)
    with pytest.raises(ValueError):
        edited_version(current, po, replacement="Vendor Return", **buyer)
    revised = edited_version(current, po, replacement="Donate", comment="Expired", **buyer)
    assert (revised.task_id, revised.officer_user_id) == ("T", "qc")
    assert (revised.status, revised.action_type, revised.action_details) == (
        "Assigned",
        "Donate",
        None,
    )
    assert revised.due_date == po.code_date - DAY
    assert (current.status, current.action_details, current.updated_at) == ("In Progress", 25, NOW)
    with pytest.raises(ValueError):
        edited_version(task(status="Completed"), po, comment="Closed", **buyer)


def test_code_date_revision_and_stale_version() -> None:
    current, po = task(action="Donate"), receipt("line")
    edit = dict(
        actor_id="buyer",
        role="Buyer",
        today=po.code_date,
        replacement="Dump",
        comment="Code date reached",
    )
    with pytest.raises(ValueError):
        edited_version(current, po, updated_at=NOW, **edit)
    revised = edited_version(current, po, updated_at=NOW + 4 * DAY, **edit)
    assert revised.due_date == po.code_date + DAY
    assert revised.status == "Assigned"
    with pytest.raises(ValueError):
        completion_outcome(revised, po, "qc", po.code_date)
