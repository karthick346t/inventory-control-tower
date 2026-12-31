from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.core.inventory_config import InventoryConfig, inventory_rules
from app.rules.tasks import due_dates
from app.rules.vendor_performance import delivery_score, performance_score
from tests.fixtures.inventory_rules import DAY, TODAY


def test_configurable_parameters() -> None:
    assert delivery_score(TODAY, TODAY + 24 * DAY) == 0
    rules = inventory_rules.model_copy(deep=True)
    rules.delivery.penalty_per_late_day = Decimal(3)
    rules.delivery.minimum_score = Decimal(10)
    assert delivery_score(TODAY, TODAY + DAY, rules) == 97
    assert delivery_score(TODAY, TODAY + 40 * DAY, rules) == 10
    rules.task.due_dates["Dump"].latest_days = 6
    assert due_dates("Dump", TODAY, TODAY, TODAY, rules).latest == TODAY + 6 * DAY
    weights = rules.vendor_performance.weights
    weights.on_time = Decimal(2)
    assert performance_score(Decimal(80), Decimal(0), Decimal(0), Decimal(0), weights) == 92


def test_invalid_settings_rejected() -> None:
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
        with pytest.raises(ValidationError):
            InventoryConfig.model_validate(data)
