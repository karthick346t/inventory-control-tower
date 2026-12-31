from decimal import Decimal

import pytest

from app.rules.recovery import completion_outcome
from tests.fixtures.inventory_rules import DAY, TODAY, receipt, task


def test_completion_validates_the_action_again_and_preserves_precision() -> None:
    po = receipt("line")
    for action, expected in (
        ("Vendor Return", "10.01"),
        ("Markdown", "7.5075"),
        ("Donate", "0"),
        ("Dump", "0"),
    ):
        recovered, lost = completion_outcome(task(action=action), po, "qc", TODAY)
        assert recovered == Decimal(expected)
        assert recovered + lost == po.inventory_cost
    for action in ("Markdown", "Vendor Return"):
        with pytest.raises(ValueError):
            completion_outcome(task(action=action), po, "qc", TODAY + DAY)
    with pytest.raises(ValueError):
        completion_outcome(task(action="Donate"), po, "qc", po.code_date)
    with pytest.raises(ValueError):
        completion_outcome(task(), po, "other", TODAY)
    po.vendor_return_allowed = False
    with pytest.raises(ValueError):
        completion_outcome(task(action="Vendor Return"), po, "qc", TODAY)
