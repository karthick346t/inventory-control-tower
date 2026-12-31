import pytest
from sqlalchemy import UniqueConstraint

from app.models import UserMaster


def test_login_email_is_unique() -> None:
    keys = [
        list(key.columns.keys())
        for key in UserMaster.__table__.constraints
        if isinstance(key, UniqueConstraint)
    ]
    assert ["email"] in keys
