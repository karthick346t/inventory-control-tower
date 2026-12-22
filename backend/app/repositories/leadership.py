from datetime import date

from sqlalchemy import Select, extract, select
from sqlalchemy.orm import Session, aliased

from app.models import Category, ICTUser, LeadershipSnapshot, UserRSC, VendorPerformance
from app.repositories.reporting import snapshot_rank
from app.schemas.leadership import FilterOptions, LeadershipFilters


DIRECTOR_ROLE_ID = 103


def is_director(session: Session, user_id: str) -> bool:
    return session.scalar(select(ICTUser.role_id).where(ICTUser.user_id == user_id)) == DIRECTOR_ROLE_ID


def filter_options(session: Session, today: date) -> FilterOptions:
    report = LeadershipSnapshot
    available = select(report).where(report.report_date <= today)
    dates = available.with_only_columns(
        extract("year", report.report_date), extract("month", report.report_date)
    ).distinct().order_by(extract("year", report.report_date), extract("month", report.report_date))
    periods: dict[int, list[int]] = {}
    for year, month in session.execute(dates):
        periods.setdefault(int(year), []).append(int(month))

    categories = select(Category.category_name, Category.category_id).where(
        Category.category_id.in_(available.with_only_columns(report.category_id))
    ).order_by(Category.category_name)
    rscs = available.with_only_columns(report.rsc_number).distinct()
    locations = select(UserRSC.region, UserRSC.rsc_number).where(
        UserRSC.rsc_number.in_(rscs)
    ).distinct().order_by(UserRSC.region, UserRSC.rsc_number)
    regions: dict[str, list[str]] = {}
    for region, rsc in session.execute(locations):
        regions.setdefault(region, []).append(rsc)
    return FilterOptions(
        periods=periods, categories=dict(session.execute(categories).all()),
        regions=regions, rscs=sorted(session.scalars(rscs)),
    )


def network_vendor_rscs(today: date) -> Select:
    return select(VendorPerformance.rsc_number).where(VendorPerformance.date <= today).distinct()


def latest_snapshots(today: date, filters: LeadershipFilters) -> Select:
    report = LeadershipSnapshot
    year = filters.year or today.year
    month = extract("month", report.report_date)
    query = select(
        report, snapshot_rank(report.report_date, month, report.rsc_number, report.category_id)
    ).where(
        report.report_date.between(date(year, 1, 1), min(today, date(year, 12, 31))),
    )
    if filters.regions:
        # Region is a property of the RSC, independent of the director's assignments.
        regional_rscs = select(UserRSC.rsc_number).where(UserRSC.region.in_(filters.regions))
        query = query.where(report.rsc_number.in_(regional_rscs))
    if filters.month:
        query = query.where(month == filters.month)
    if filters.categories:
        query = query.where(report.category_id.in_(filters.categories))
    if filters.rscs:
        query = query.where(report.rsc_number.in_(filters.rscs))

    ranked = query.subquery()
    return select(aliased(report, ranked)).where(ranked.c.snapshot_rank == 1)
