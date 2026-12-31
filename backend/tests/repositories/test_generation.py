import pytest

from app.repositories.generation import inventory
from tests.fixtures.buyer import TODAY, BuyerFixture


def test_receipt_date_and_positive_balance_gate_generation(buyer_data: BuyerFixture) -> None:
    buyer_data.line("received", elapsed=0)
    buyer_data.line("future", elapsed=-1)
    buyer_data.line("cleared", qty=0)
    rows = inventory(buyer_data.session, TODAY)
    assert [(po.po_id, category) for po, category in rows] == [("received", "F")]
