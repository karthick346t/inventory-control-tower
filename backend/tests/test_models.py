import unittest
from decimal import Decimal

from sqlalchemy import DateTime, Numeric, UniqueConstraint, inspect
from sqlalchemy.orm import configure_mappers

from app.models import (
    ICTBase,
    ICTUser,
    Notification,
    PlatformBase,
    TaskLog,
    TaskVersion,
    UserMaster,
)


class ModelTests(unittest.TestCase):
    def test_database_boundaries(self) -> None:
        self.assertIsNot(PlatformBase.metadata, ICTBase.metadata)
        self.assertEqual(set(PlatformBase.metadata.tables), {"sobeys.user_master"})
        self.assertNotIn("sobeys.user_master", ICTBase.metadata.tables)
        self.assertEqual(len(ICTBase.metadata.tables), 14)
        for base in (PlatformBase, ICTBase):
            for table in base.metadata.tables.values():
                self.assertEqual(table.schema, "sobeys")
                for fk in table.foreign_keys:
                    self.assertIs(fk.column.table.metadata, base.metadata)
        self.assertFalse(inspect(UserMaster).relationships)
        self.assertNotIn("password_hash", ICTUser.__table__.c)

    def test_composite_key_order(self) -> None:
        keys = {
            table.name: tuple(table.primary_key.columns.keys())
            for table in ICTBase.metadata.tables.values()
            if len(table.primary_key) > 1
        }
        self.assertEqual(keys, {
            "platform_role": ("role_id", "screen_no"),
            "platform_user_category_mapping": ("user_id", "category_id"),
            "platform_user_rsc_mapping": ("user_id", "rsc_number"),
            "fact_task": ("task_id", "updated_at"),
            "fact_leadership": ("report_date", "rsc_number", "category_id"),
            "fact_vendor_performance": ("vendor_id", "date", "rsc_number"),
        })

    def test_mapper_relationships(self) -> None:
        configure_mappers()
        relationships = inspect(TaskVersion).relationships
        for role, column in (
            ("buyer", "buyer_user_id"),
            ("officer", "officer_user_id"),
            ("executor", "executed_user_id"),
        ):
            self.assertEqual(relationships[role].local_columns, {TaskVersion.__table__.c[column]})
            self.assertIs(relationships[role].mapper.class_, ICTUser)
        for mapper in ICTBase.registry.mappers:
            for relation in mapper.relationships:
                self.assertNotIn("delete", relation.cascade)
                self.assertEqual(relation.lazy, "select")

    def test_notification_references_exact_version(self) -> None:
        relation = inspect(Notification).relationships.task_version
        self.assertIs(relation.mapper.class_, TaskVersion)
        self.assertEqual(
            [(local.name, remote.name) for local, remote in relation.local_remote_pairs],
            [("task_id", "task_id"), ("task_updated_at", "updated_at")],
        )
        self.assertFalse(TaskLog.__table__.c.task_id.foreign_keys)
        self.assertIn("rsc_number_article_id__po_id", TaskVersion.__table__.c)

    def test_task_log_mirrors_version(self) -> None:
        log = TaskLog.__table__
        source = TaskVersion.__table__
        self.assertEqual(set(log.c.keys()), set(source.c.keys()) | {"log_id"})
        self.assertEqual(list(log.primary_key.columns.keys()), ["log_id"])
        self.assertIn(["task_id", "updated_at"], [
            list(key.columns.keys()) for key in log.constraints if isinstance(key, UniqueConstraint)
        ])
        for column in source.c:
            mirror = log.c[column.name]
            self.assertEqual(str(mirror.type), str(column.type))
            self.assertEqual(mirror.nullable, column.nullable)
            self.assertEqual({fk.target_fullname for fk in mirror.foreign_keys},
                             {fk.target_fullname for fk in column.foreign_keys})

    def test_ict_column_types_and_defaults(self) -> None:
        columns = [col for table in ICTBase.metadata.tables.values() for col in table.c]
        self.assertEqual(len(columns), 113)
        timestamps = [col.type for col in columns if isinstance(col.type, DateTime)]
        self.assertEqual(len(timestamps), 6)
        self.assertTrue(all(timestamp.timezone for timestamp in timestamps))
        money = [col.type for col in columns if isinstance(col.type, Numeric)]
        self.assertEqual(len(money), 13)
        for amount in money:
            self.assertIs(amount.python_type, Decimal)
            self.assertEqual((amount.precision, amount.scale), (15, 2))
        self.assertEqual(
            {col.name: str(col.server_default.arg) for col in columns if col.server_default},
            {"is_active": "false", "is_read": "false", "log_id": "'LOG-' || gen_random_uuid()::text"},
        )
