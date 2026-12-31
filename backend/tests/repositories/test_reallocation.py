import pytest

from app.features import reallocation as service
from app.models import ICTUser, UserRSC
from tests.fixtures.reallocation import ReallocationFixture


def test_owner_requires_permanent_category_and_rsc(allocation: ReallocationFixture) -> None:
    assert list(service.categories(allocation.db)) == ["A", "B"]
    assert service.lookup(allocation.db, allocation.platform, "A").name == "Allocated"
    allocation.db.get(ICTUser, "other").category_id = "A"
    with pytest.raises(service.Conflict):
        service.lookup(allocation.db, allocation.platform, "A")
    allocation.db.add(UserRSC(user_id="buyer", rsc_number="3", region="North"))
    allocation.db.get(ICTUser, "other").category_id = "B"
    with pytest.raises(service.Conflict):
        service.lookup(allocation.db, allocation.platform, "A")
