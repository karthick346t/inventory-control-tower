import pytest
from pydantic import ValidationError

from app.schemas.officer import OfficerFilters


def test_pending_is_not_an_officer_status() -> None:
    with pytest.raises(ValidationError):
        OfficerFilters(statuses=["Pending"])
