from datetime import timedelta

import pytest

from app.features.completed_tasks import list_tasks
from app.schemas.completed_tasks import TaskFilters
from tests.fixtures.buyer import NOW, TODAY, ZONE, BuyerFixture


def test_completed_filters_and_future_completion(buyer_data: BuyerFixture) -> None:
    buyer_data.line("a")
    buyer_data.version("a", "Pending")
    buyer_data.version("a", "Completed", 13)
    assert list_tasks(buyer_data.session, TaskFilters(), TODAY, ZONE, NOW).total == 0
    later = NOW + timedelta(hours=2)
    assert (
        list_tasks(buyer_data.session, TaskFilters(categories=["D"]), TODAY, ZONE, later).total == 0
    )
    assert (
        list_tasks(buyer_data.session, TaskFilters(categories=["F"]), TODAY, ZONE, later).total == 1
    )
