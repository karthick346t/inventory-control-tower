import pytest

from app.models import Notification
from app.repositories.notifications import mark_read, unread_count
from tests.fixtures.buyer import BuyerFixture


def test_read_all_is_idempotent_and_recipient_scoped(buyer_data: BuyerFixture) -> None:
    for user in ("buyer", "officer"):
        buyer_data.session.add(
            Notification(notification_id=user, recipient_user_id=user, is_read=False)
        )
    for _ in range(2):
        mark_read(buyer_data.session, "buyer", None)
        assert unread_count(buyer_data.session, "buyer") == 0
        assert unread_count(buyer_data.session, "officer") == 1
