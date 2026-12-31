import pytest

from app.models import RoleScreen
from app.repositories.access import membership
from tests.fixtures.buyer import BuyerFixture


def test_conflicting_role_names_deny_membership(buyer_data: BuyerFixture) -> None:
    buyer_data.session.add(RoleScreen(role_id=100, screen_no="2", role_name="Admin"))
    assert membership(buyer_data.session, "buyer") is None
