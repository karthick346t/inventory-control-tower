import pytest

from app.models import ICTUser


def test_permanent_category_optional_for_network_roles() -> None:
    category = ICTUser.__table__.c.category_id
    assert category.nullable
    assert next(iter(category.foreign_keys)).target_fullname == "sobeys.dim_category.category_id"
