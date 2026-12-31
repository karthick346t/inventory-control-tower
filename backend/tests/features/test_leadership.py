import pytest
from pydantic import ValidationError

from app.features.access import AccessDenied
from app.features.leadership import insights, rsc_performance
from app.models import ICTUser
from app.schemas.leadership import LeadershipFilters, RankingFilters
from tests.fixtures.leadership import LeadershipFixture


def test_combined_filters_and_full_year_trend(leadership_data: LeadershipFixture) -> None:
    filters = LeadershipFilters(month=2, regions=["East"], categories=["X"], rscs=["A", "D"])
    report = insights(leadership_data.session, filters, leadership_data.today)
    assert [point.recovered for point in report.trend] == [1, 9]
    assert report.totals.total_inventory == 20
    assert report.totals.critical_inventory == 10
    assert report.totals.at_risk == 11
    assert [item.percentage for item in report.severity] == [45, 5, 50]
    assert (report.actions[0].recovered, report.actions[0].lost) == (9, 1)
    assert report.actions[1].lost is None


def test_director_without_mappings_sees_all_categories_and_unmapped_rsc(
    leadership_data: LeadershipFixture,
) -> None:
    report = insights(leadership_data.session, LeadershipFilters(month=2), leadership_data.today)
    assert report.totals.recovered == 1011
    records = rsc_performance(
        leadership_data.session, RankingFilters(month=2), leadership_data.today
    ).records
    assert [row.rsc_number for row in records] == ["D", "A", "B"]
    selected = LeadershipFilters(month=2, categories=["Z"], regions=["East"])
    assert (
        insights(leadership_data.session, selected, leadership_data.today).totals.recovered == 500
    )


def test_missing_and_zero_are_distinct(leadership_data: LeadershipFixture) -> None:
    for filters in (LeadershipFilters(categories=["missing"]), LeadershipFilters(rscs=["missing"])):
        assert insights(leadership_data.session, filters, leadership_data.today).totals is None
    zero = insights(leadership_data.session, LeadershipFilters(rscs=["C"]), leadership_data.today)
    assert zero.totals.total_inventory == 0
    assert all((item.percentage is None for item in zero.severity))
    with pytest.raises(ValidationError):
        RankingFilters(count=0)


def test_wrong_role_and_missing_identity_denied(leadership_data: LeadershipFixture) -> None:
    leadership_data.session.info.pop("subject")
    with pytest.raises(AccessDenied):
        insights(leadership_data.session, LeadershipFilters(), leadership_data.today)
    leadership_data.session.info["subject"] = "lead"
    leadership_data.session.get(ICTUser, "lead").role_id = 100
    with pytest.raises(AccessDenied):
        rsc_performance(leadership_data.session, RankingFilters(), leadership_data.today)
