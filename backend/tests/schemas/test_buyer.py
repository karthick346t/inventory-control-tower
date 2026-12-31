import pytest
from pydantic import ValidationError

from app.schemas.buyer import ReviewRequest, WorklistFilters


def test_review_requires_a_selection() -> None:
    with pytest.raises(ValidationError):
        ReviewRequest(task_ids=[])


@pytest.mark.parametrize(
    "bounds",
    ({"min_cost": -1}, {"max_cost": -1}, {"min_cost": 11, "max_cost": 10}),
    ids=["negative-min", "negative-max", "reversed"],
)
def test_cost_bounds_reject_negative_and_reversed_ranges(bounds: dict[str, int]) -> None:
    with pytest.raises(ValidationError):
        WorklistFilters(**bounds)
