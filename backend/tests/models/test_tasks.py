import pytest
from sqlalchemy import inspect
from sqlalchemy.orm import configure_mappers

from app.models import ICTBase, ICTUser, TaskVersion


def test_mapper_relationships() -> None:
    configure_mappers()
    relationships = inspect(TaskVersion).relationships
    for role, column in (
        ("buyer", "buyer_user_id"),
        ("officer", "officer_user_id"),
        ("executor", "executed_user_id"),
    ):
        assert relationships[role].local_columns == {TaskVersion.__table__.c[column]}
        assert relationships[role].mapper.class_ is ICTUser
    for mapper in ICTBase.registry.mappers:
        for relation in mapper.relationships:
            assert "delete" not in relation.cascade
            assert relation.lazy == "select"
