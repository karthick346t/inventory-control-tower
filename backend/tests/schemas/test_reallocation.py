import pytest
from pydantic import ValidationError

from app.schemas.reallocation import Review


def test_pending_is_not_a_decision() -> None:
    with pytest.raises(ValidationError):
        Review(expected_status="Approved", decision="Pending")
