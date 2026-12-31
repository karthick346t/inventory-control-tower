from decimal import Decimal

import pytest
from sqlalchemy import DateTime, Numeric, inspect

from app.models import ICTBase, ICTUser, PlatformBase, UserMaster


def test_database_boundaries() -> None:
    assert PlatformBase.metadata is not ICTBase.metadata
    assert set(PlatformBase.metadata.tables) == {"sobeys.user_master"}
    assert "sobeys.user_master" not in ICTBase.metadata.tables
    assert len(ICTBase.metadata.tables) == 14
    for base in (PlatformBase, ICTBase):
        for table in base.metadata.tables.values():
            assert table.schema == "sobeys"
            for fk in table.foreign_keys:
                assert fk.column.table.metadata is base.metadata
    assert not inspect(UserMaster).relationships
    assert "password_hash" not in ICTUser.__table__.c


def test_composite_key_order() -> None:
    keys = {
        table.name: tuple(table.primary_key.columns.keys())
        for table in ICTBase.metadata.tables.values()
        if len(table.primary_key) > 1
    }
    assert keys == {
        "platform_role": ("role_id", "screen_no"),
        "platform_user_category_mapping": ("user_id", "category_id"),
        "platform_user_rsc_mapping": ("user_id", "rsc_number"),
        "fact_task": ("task_id", "updated_at"),
        "fact_leadership": ("report_date", "rsc_number", "category_id"),
        "fact_vendor_performance": ("vendor_id", "date", "rsc_number"),
    }


def test_ict_column_types_and_defaults() -> None:
    columns = [col for table in ICTBase.metadata.tables.values() for col in table.c]
    assert len(columns) == 113
    timestamps = [col.type for col in columns if isinstance(col.type, DateTime)]
    assert len(timestamps) == 6
    assert all((timestamp.timezone for timestamp in timestamps))
    money = [col.type for col in columns if isinstance(col.type, Numeric)]
    assert len(money) == 13
    for amount in money:
        assert amount.python_type is Decimal
        assert (amount.precision, amount.scale) == (15, 2)
    assert {col.name: str(col.server_default.arg) for col in columns if col.server_default} == {
        "is_active": "false",
        "is_read": "false",
        "log_id": "'LOG-' || gen_random_uuid()::text",
    }
