import pytest
from pydantic import ValidationError

from app.schemas.notifications import NotificationFilters


def test_reject_recipient_override() -> None:
    with pytest.raises(ValidationError):
        NotificationFilters(recipient_user_id="other")
