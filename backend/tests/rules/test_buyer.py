import pytest

from app.rules.buyer import alert_type, recommendation
from tests.fixtures.inventory_rules import DAY, TODAY, receipt


def test_recommendation_tracks_eligibility_window() -> None:
    po = receipt("line")
    assert recommendation(po, "High", TODAY)[0] == "Vendor Return"
    po.vendor_return_allowed = False
    assert recommendation(po, "High", TODAY) == ("Markdown", ["Markdown", "Donate", "Dump"])
    assert recommendation(po, "Medium", TODAY + DAY) == ("Donate", ["Donate", "Dump"])
    assert recommendation(po, "Medium", po.code_date) == ("Dump", ["Dump"])


def test_inconsistent_freshness_dates_have_no_alert() -> None:
    po = receipt("line")
    po.code_date = po.stop_sell_date - DAY
    assert alert_type(po, TODAY) is None
    po.code_date = TODAY
    po.stop_sell_date = po.po_date_received
    assert alert_type(po, TODAY) is None
