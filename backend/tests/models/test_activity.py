import pytest
from sqlalchemy import UniqueConstraint, inspect

from app.models import Notification, TaskLog, TaskVersion


def test_notification_references_exact_version() -> None:
    relation = inspect(Notification).relationships.task_version
    assert relation.mapper.class_ is TaskVersion
    assert [(local.name, remote.name) for local, remote in relation.local_remote_pairs] == [
        ("task_id", "task_id"),
        ("task_updated_at", "updated_at"),
    ]
    assert not TaskLog.__table__.c.task_id.foreign_keys
    assert "rsc_number_article_id__po_id" in TaskVersion.__table__.c


def test_task_log_mirrors_version() -> None:
    log = TaskLog.__table__
    source = TaskVersion.__table__
    assert set(log.c.keys()) == set(source.c.keys()) | {"log_id"}
    assert list(log.primary_key.columns.keys()) == ["log_id"]
    assert ["task_id", "updated_at"] in [
        list(key.columns.keys()) for key in log.constraints if isinstance(key, UniqueConstraint)
    ]
    for column in source.c:
        mirror = log.c[column.name]
        assert str(mirror.type) == str(column.type)
        assert mirror.nullable == column.nullable
        assert {fk.target_fullname for fk in mirror.foreign_keys} == {
            fk.target_fullname for fk in column.foreign_keys
        }
