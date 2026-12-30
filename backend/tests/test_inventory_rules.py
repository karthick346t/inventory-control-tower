import unittest
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from pydantic import ValidationError

from app.core.inventory_config import InventoryConfig, inventory_rules
from app.models import PurchaseOrder, TaskVersion
from app.rules.recovery import completion_outcome
from app.rules.tasks import due_dates, edited_version, eligible_actions
from app.rules.vendor_performance import delivery_score, monthly_performance, performance_score

TODAY = date(2026, 12, 10)
NOW = datetime(2026, 12, 10, 12, tzinfo=UTC)
DAY = timedelta(days=1)


def receipt(line: str, received: date = TODAY, rsc: str = "A", vendor: str = "V") -> PurchaseOrder:
    return PurchaseOrder(
        rsc_number_article_id__po_id=line, vendor_id=vendor, rsc_number=rsc,
        po_scheduled_date=TODAY, po_date_received=received, qty_received=20, qty=10,
        inventory_cost=Decimal("10.01"), vendor_return_allowed=True,
        stop_sell_date=TODAY, code_date=TODAY + 4 * DAY,
    )


def task(key: str = "T", action: str = "Markdown", status: str = "In Progress") -> TaskVersion:
    return TaskVersion(
        task_id=key, officer_user_id="qc", status=status, action_type=action, alert_type="High",
        action_details=25 if action == "Markdown" else None, updated_at=NOW, qty=10,
        due_date=TODAY, rsc_number_article_id__po_id="line",
    )


class TaskRuleTests(unittest.TestCase):
    def test_due_suggestions_equal_today_fall_back_to_last_day(self) -> None:
        for action in ("Markdown", "Vendor Return"):
            for days, expected in [(5, 3), (2, 2), (1, 1), (0, 0)]:
                dates = due_dates(action, TODAY, TODAY + days * DAY, TODAY + 10 * DAY)
                self.assertEqual(dates.earliest, TODAY)
                self.assertEqual(dates.latest, TODAY + days * DAY)
                self.assertEqual(dates.suggested, TODAY + expected * DAY)
            with self.assertRaises(ValueError):
                due_dates(action, TODAY, TODAY - DAY, TODAY + DAY)
        for days, expected in [(6, 3), (3, 2), (2, 1), (1, 0)]:
            dates = due_dates("Donate", TODAY, TODAY, TODAY + days * DAY)
            self.assertEqual(dates.suggested, TODAY + expected * DAY)
            self.assertEqual(dates.latest, TODAY + (days - 1) * DAY)
        with self.assertRaises(ValueError):
            due_dates("Donate", TODAY, TODAY, TODAY)
        dump = due_dates("Dump", TODAY, TODAY, TODAY)
        self.assertEqual((dump.suggested, dump.latest), (TODAY + DAY, TODAY + 4 * DAY))

    def test_eligibility_and_code_date_priority(self) -> None:
        po = receipt("line")
        self.assertEqual(eligible_actions(po, "Low", TODAY), [])
        self.assertEqual(eligible_actions(po, "High", TODAY - DAY), [])
        self.assertIn("Vendor Return", eligible_actions(po, "High", TODAY))
        for flag in (False, None):
            po.vendor_return_allowed = flag
            self.assertNotIn("Vendor Return", eligible_actions(po, "High", TODAY))
        self.assertEqual(eligible_actions(po, "Medium", TODAY + DAY), ["Donate", "Dump"])
        self.assertEqual(eligible_actions(po, "Medium", po.code_date), ["Dump"])
        po.code_date = TODAY
        self.assertEqual(eligible_actions(po, "High", TODAY), ["Dump"])
        po.qty = 0
        self.assertEqual(eligible_actions(po, "High", TODAY), ["Dump"])

    def test_valid_action_is_locked_but_due_dates_are_editable(self) -> None:
        current = task(action="Dump")
        po = receipt("line")
        edit = dict(actor_id="buyer", role="Buyer", today=TODAY, updated_at=NOW + timedelta(minutes=1))
        for days in (0, 4):
            version = edited_version(current, po, due_date=TODAY + days * DAY, comment="Update", **edit)
            self.assertEqual(version.due_date, TODAY + days * DAY)
            self.assertEqual(version.status, "In Progress")
            self.assertEqual(version.executed_user_id, "buyer")
        for days in (-1, 5):
            with self.assertRaises(ValueError):
                edited_version(current, po, due_date=TODAY + days * DAY, **edit)
        with self.assertRaises(ValueError):
            edited_version(current, po, replacement="Donate", **edit)

    def test_revision_and_officer_comments_do_not_mutate_history(self) -> None:
        po, current = receipt("line"), task()
        edit = dict(today=TODAY + DAY, updated_at=NOW + DAY)
        for status in ("Assigned", "In Progress"):
            current.status = status
            officer = dict(actor_id="qc", role="QC Officer", **edit)
            comment = edited_version(current, po, comment="Expired", **officer)
            self.assertEqual((comment.status, comment.action_type), (status, "Markdown"))
            with self.assertRaises(ValueError):
                edited_version(current, po, due_date=TODAY, **officer)
        buyer = dict(actor_id="buyer", role="Buyer", **edit)
        with self.assertRaises(ValueError):
            edited_version(current, po, replacement="Vendor Return", **buyer)
        revised = edited_version(current, po, replacement="Donate", comment="Expired", **buyer)
        self.assertEqual((revised.task_id, revised.officer_user_id), ("T", "qc"))
        self.assertEqual((revised.status, revised.action_type, revised.action_details), ("Assigned", "Donate", None))
        self.assertEqual(revised.due_date, po.code_date - DAY)
        self.assertEqual((current.status, current.action_details, current.updated_at), ("In Progress", 25, NOW))
        with self.assertRaises(ValueError):
            edited_version(task(status="Completed"), po, comment="Closed", **buyer)

    def test_code_date_revision_and_stale_version(self) -> None:
        current, po = task(action="Donate"), receipt("line")
        edit = dict(actor_id="buyer", role="Buyer", today=po.code_date, replacement="Dump", comment="Code date reached")
        with self.assertRaises(ValueError):
            edited_version(current, po, updated_at=NOW, **edit)
        revised = edited_version(current, po, updated_at=NOW + 4 * DAY, **edit)
        self.assertEqual(revised.due_date, po.code_date + DAY)
        self.assertEqual(revised.status, "Assigned")
        with self.assertRaises(ValueError):
            completion_outcome(revised, po, "qc", po.code_date)

    def test_completion_validates_the_action_again_and_preserves_precision(self) -> None:
        po = receipt("line")
        for action, expected in (
            ("Vendor Return", "10.01"), ("Markdown", "7.5075"), ("Donate", "0"), ("Dump", "0"),
        ):
            recovered, lost = completion_outcome(task(action=action), po, "qc", TODAY)
            self.assertEqual(recovered, Decimal(expected))
            self.assertEqual(recovered + lost, po.inventory_cost)
        for action in ("Markdown", "Vendor Return"):
            with self.assertRaises(ValueError):
                completion_outcome(task(action=action), po, "qc", TODAY + DAY)
        with self.assertRaises(ValueError):
            completion_outcome(task(action="Donate"), po, "qc", po.code_date)
        with self.assertRaises(ValueError):
            completion_outcome(task(), po, "other", TODAY)
        po.vendor_return_allowed = False
        with self.assertRaises(ValueError):
            completion_outcome(task(action="Vendor Return"), po, "qc", TODAY)


class VendorRuleTests(unittest.TestCase):
    def test_received_lines_and_all_completed_tasks_have_separate_denominators(self) -> None:
        lines = [receipt("line"), receipt("second", TODAY - DAY), receipt("future", TODAY + DAY),
                 receipt("third", rsc="B"), receipt("other", vendor="Other")]
        lines[0].po_scheduled_date = TODAY - 2 * DAY
        events = [task(str(i), action, "Completed") for i, action in enumerate(
            ["Markdown", "Vendor Return", "Donate", "Dump"]
        )]
        events[1].qty = 2
        events[2].qty = 4
        events[3].qty = 8
        events.append(task("older", "Dump", "Completed"))
        events[-1].updated_at = NOW - 15 * DAY
        events.append(task("tomorrow", "Dump", "Completed"))
        events[-1].updated_at = datetime(2026, 12, 10, 20, tzinfo=UTC)
        results = monthly_performance(lines, [*events, task("open")], TODAY)
        self.assertEqual(len(results), 3)
        vendor = results["V", "A"]
        self.assertEqual((vendor.received_lines, vendor.completed_tasks), (2, 4))
        self.assertEqual(vendor.on_time_pct, 95)
        self.assertEqual((vendor.vendor_return_pct, vendor.donate_pct, vendor.dump_pct), (Decimal("2.5"), 5, 10))
        self.assertEqual(vendor.score, Decimal("94.375"))
        self.assertIsNone(results["V", "B"].score)

    def test_earlier_receipt_and_duplicate_completion(self) -> None:
        lines = [receipt("line", TODAY - 15 * DAY)]
        event = task(status="Completed")
        metrics = monthly_performance(lines, [event], TODAY)["V", "A"]
        self.assertEqual(metrics.received_lines, 0)
        self.assertEqual(metrics.dump_pct, 0)
        self.assertIsNone(metrics.on_time_pct)
        with self.assertRaises(ValueError):
            monthly_performance(lines, [event, event], TODAY)

    def test_configurable_parameters(self) -> None:
        self.assertEqual(delivery_score(TODAY, TODAY + 24 * DAY), 0)
        rules = inventory_rules.model_copy(deep=True)
        rules.delivery.penalty_per_late_day = Decimal(3)
        rules.delivery.minimum_score = Decimal(10)
        self.assertEqual(delivery_score(TODAY, TODAY + DAY, rules), 97)
        self.assertEqual(delivery_score(TODAY, TODAY + 40 * DAY, rules), 10)
        rules.task.due_dates["Dump"].latest_days = 6
        self.assertEqual(due_dates("Dump", TODAY, TODAY, TODAY, rules).latest, TODAY + 6 * DAY)
        weights = rules.vendor_performance.weights
        weights.on_time = Decimal(2)
        self.assertEqual(performance_score(Decimal(80), Decimal(0), Decimal(0), Decimal(0), weights), 92)

    def test_invalid_settings_rejected(self) -> None:
        for path, value in (
            (("reporting_defaults", "completed_task_days"), 0),
            (("reporting_defaults", "completed_task_days"), 1.5),
            (("reporting_defaults", "leadership_period"), "unknown"),
            (("reporting_defaults", "recovery_medium_pct"), 80),
            (("reporting_defaults", "recovery_high_pct"), 59),
            (("reporting_defaults", "recovery_high_pct"), 101),
            (("reporting_defaults", "recovery_medium_pct"), -1),
            (("task", "due_dates", "Donate", "latest_days"), 0),
            (("task", "due_dates", "Dump", "suggestion_days"), 5),
            (("delivery", "minimum_score"), 101),
            (("vendor_performance", "weights", "dump"), -1),
        ):
            data = inventory_rules.model_dump()
            target = data
            for field in path[:-1]:
                target = target[field]
            target[path[-1]] = value
            with self.assertRaises(ValidationError):
                InventoryConfig.model_validate(data)
