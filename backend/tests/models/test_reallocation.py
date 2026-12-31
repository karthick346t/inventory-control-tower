import pytest
from sqlalchemy import CheckConstraint

from app.models import ReallocationRequest


def test_same_day_request_allowed_by_storage() -> None:
    (window,) = [
        key for key in ReallocationRequest.__table__.constraints if isinstance(key, CheckConstraint)
    ]
    assert str(window.sqltext) == "(till_date >= from_date)"
