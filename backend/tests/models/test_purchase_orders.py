import pytest
from sqlalchemy import CheckConstraint

from app.models import PurchaseOrder


def test_cleared_stock_requires_zero_cost() -> None:
    checks = {
        key.name: str(key.sqltext)
        for key in PurchaseOrder.__table__.constraints
        if isinstance(key, CheckConstraint)
    }
    assert checks["chk_zero_qty_zero_cost"] == "((qty <> 0) OR (inventory_cost = (0)::numeric))"
