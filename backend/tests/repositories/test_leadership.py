import pytest

from app.features.access import AccessDenied
from app.features.leadership import options, rsc_performance
from app.models import Category, ICTUser, ReallocationRequest, RoleScreen, UserCategory, UserRSC
from app.schemas.leadership import RankingFilters
from tests.fixtures.leadership import LeadershipFixture


def test_network_options_preserve_unmapped_rsc_and_exclude_future_data(
    leadership_data: LeadershipFixture,
) -> None:
    leadership_data.session.add(Category(category_id="X", category_name="Fresh"))
    leadership_data.session.add(Category(category_id="future", category_name="Later"))
    leadership_data.add("E", "future", "2026-03-01", 5, 1)
    result = options(leadership_data.session, leadership_data.today)
    assert result.periods == {2025: [2], 2026: [1, 2]}
    assert result.categories == {"Fresh": "X"}
    assert result.regions == {"East": ["A", "C"], "West": ["B"]}
    assert result.rscs == ["A", "B", "C", "D"]
    leadership_data.session.info["subject"] = "unknown"
    with pytest.raises(AccessDenied):
        options(leadership_data.session, leadership_data.today)


def test_current_allocation_ignores_temporary_access(leadership_data: LeadershipFixture) -> None:
    leadership_data.session.add_all(
        [
            RoleScreen(role_id=100, screen_no="1", role_name="Buyer"),
            RoleScreen(role_id=101, screen_no="2", role_name="QC Officer"),
            RoleScreen(role_id=102, screen_no="2", role_name="IC Officer"),
            ICTUser(user_id="owner", user_name="Permanent", role_id=100, category_id="X"),
            ICTUser(user_id="cover", user_name="Temporary", role_id=100, category_id="Y"),
            ICTUser(user_id="qc", user_name="Quality", role_id=101),
            ICTUser(user_id="ic", user_name="Inventory", role_id=102),
            UserCategory(user_id="cover", category_id="X", is_active=True),
            UserCategory(user_id="qc", category_id="X", is_active=True),
            UserCategory(user_id="ic", category_id="Y", is_active=True),
            UserCategory(user_id="ic", category_id="X", is_active=False),
            ReallocationRequest(
                request_id="leave",
                category_id="X",
                requester_user_id="cover",
                responsible_user_id="owner",
                action_status="Approved",
                from_date=leadership_data.today,
                till_date=leadership_data.today,
            ),
        ]
    )
    for user in ("owner", "cover", "qc", "ic"):
        leadership_data.session.add(UserRSC(user_id=user, rsc_number="A", region="East"))

    for category, expected in [
        ("X", ("Permanent", "QC Officer", "Quality")),
        ("Y", ("Temporary", "IC Officer", "Inventory")),
    ]:
        filters = RankingFilters(
            year=2026, month=2, categories=[category], rscs=["A", "B"], regions=["East"]
        )
        (row,) = rsc_performance(leadership_data.session, filters, leadership_data.today).records
        allocation = row.allocation
        assert (allocation.buyer, allocation.officer_role, allocation.officer) == expected

    missing = RankingFilters(categories=["X"], rscs=["B"])
    (row,) = rsc_performance(leadership_data.session, missing, leadership_data.today).records
    assert row.allocation.buyer is None
    assert row.allocation.officer is None
    assert row.allocation.officer_role == "QC Officer"
    for categories in ([], ["X", "Y"]):
        filters = RankingFilters(categories=categories, rscs=["A"])
        (row,) = rsc_performance(leadership_data.session, filters, leadership_data.today).records
        assert row.allocation is None
