from datetime import timedelta

import pytest
from pydantic import ValidationError

from app.schemas.completed_tasks import TaskFilters
from tests.fixtures.completed_tasks import TODAY, CompletedTasksFixture


def test_invalid_parameters() -> None:
    for params in (
        {"from_date": TODAY, "to_date": TODAY - timedelta(days=1)},
        {"page": 0},
        {"page_size": 101},
        {"sort_by": "cost_at_risk"},
        {"sort_order": "sideways"},
        {"alert_types": ["Low"]},
        {"user_id": "other"},
    ):
        with pytest.raises(ValidationError):
            TaskFilters(**params)
