from collections.abc import Iterator
from contextlib import ExitStack

import pytest

from tests.fixtures.auth import AuthenticationFixture
from tests.fixtures.buyer import BuyerFixture
from tests.fixtures.completed_tasks import CompletedTasksFixture
from tests.fixtures.leadership import LeadershipFixture
from tests.fixtures.reallocation import ReallocationFixture
from tests.fixtures.reporting import ReportingFixture
from tests.fixtures.vendor_performance import VendorFixture


@pytest.fixture
def cleanup() -> Iterator[ExitStack]:
    """Release patches, clients and isolated sessions in reverse acquisition order."""
    with ExitStack() as stack:
        yield stack


@pytest.fixture
def auth_client(cleanup: ExitStack) -> AuthenticationFixture:
    return AuthenticationFixture(cleanup)


@pytest.fixture
def buyer_data(cleanup: ExitStack) -> BuyerFixture:
    return BuyerFixture(cleanup)


@pytest.fixture
def completed(cleanup: ExitStack) -> CompletedTasksFixture:
    return CompletedTasksFixture(cleanup)


@pytest.fixture
def leadership_data(cleanup: ExitStack) -> LeadershipFixture:
    return LeadershipFixture(cleanup)


@pytest.fixture
def allocation(cleanup: ExitStack) -> ReallocationFixture:
    return ReallocationFixture(cleanup)


@pytest.fixture
def reporting(cleanup: ExitStack) -> ReportingFixture:
    return ReportingFixture(cleanup)


@pytest.fixture
def vendor_data(cleanup: ExitStack) -> VendorFixture:
    return VendorFixture(cleanup)
