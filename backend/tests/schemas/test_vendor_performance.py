import pytest
from pydantic import ValidationError

from app.schemas.vendor_performance import VendorFilters
from tests.fixtures.vendor_performance import VendorFixture


def test_reject_removed_filter_and_invalid_sort() -> None:
    for params in ({"scores": [80]}, {"sort_order": "other"}):
        with pytest.raises(ValidationError):
            VendorFilters(**params)
