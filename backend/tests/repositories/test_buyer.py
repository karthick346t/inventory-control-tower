import pytest

from app.features import buyer, officer
from app.models import Vendor
from app.schemas.buyer import Scope
from app.schemas.officer import OfficerFilters
from tests.fixtures.buyer import NOW, BuyerFixture


def test_master_vendors_are_independent_of_scope(buyer_data: BuyerFixture) -> None:
    buyer_data.session.add(Vendor(vendor_id="Z", vendor_name="Apple"))
    buyer_data.line("x", rsc="C", vendor="W")
    buyer_data.version("x", "Assigned")
    expected = ["Z", "V", "W"]
    assert list(buyer_data.page(categories=["D"]).vendors) == expected
    assert list(buyer.insights(buyer_data.session, NOW, Scope()).vendors) == expected
    buyer_data.officer_scope()
    page = officer.worklist(buyer_data.session, NOW, OfficerFilters(vendors=["W"]))
    assert list(page.vendors) == expected
    assert page.total == 0
