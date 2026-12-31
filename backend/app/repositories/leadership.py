from datetime import date

from sqlalchemy import Select, extract, literal, select, union_all
from sqlalchemy.orm import Session, aliased

from app.models import Category, ICTUser, LeadershipSnapshot, RoleScreen, UserCategory, UserRSC, Vendor, VendorPerformance
from app.repositories.buyer import officer_mappings
from app.repositories.generation import permanent_buyers
from app.repositories.reporting import snapshot_rank
from app.repositories.vendor_performance import monthly_vendors, scoped_snapshots, vendor_scores
from app.schemas.leadership import FilterOptions, LeadershipFilters
from app.schemas.vendor_performance import VendorSummary


def reporting_entities(session: Session, today: date) -> list[tuple[str, str, str]]:
    """Network dimensions for Leadership, independent of the current dashboard selection."""
    rsc = LeadershipSnapshot.rsc_number
    vendor_rsc = VendorPerformance.rsc_number
    query = union_all(
        select(literal("categories"), Category.category_id, Category.category_name),
        select(literal("vendors"), Vendor.vendor_id, Vendor.vendor_name),
        select(literal("regions"), UserRSC.region, UserRSC.region).distinct(),
        select(literal("rscs"), rsc, rsc).where(LeadershipSnapshot.report_date <= today).distinct(),
        select(literal("rscs"), vendor_rsc, vendor_rsc).where(VendorPerformance.date <= today).distinct(),
    )
    return [(kind, key, name) for kind, key, name in session.execute(query) if key and name]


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


def regional_rscs(regions: list[str]) -> Select:
    return select(UserRSC.rsc_number).where(UserRSC.region.in_(regions))


def category_labels(session: Session, ids: set[str]) -> dict[str, str]:
    query = select(Category.category_id, Category.category_name).where(Category.category_id.in_(ids))
    return dict(session.execute(query).all())


def ranked_vendors(
    session: Session, today: date, filters: LeadershipFilters, month: int,
    ids: list[str], bottom: bool, limit: int,
) -> list[VendorSummary]:
    locations = network_vendor_rscs(today)
    if filters.regions:
        locations = locations.where(VendorPerformance.rsc_number.in_(regional_rscs(filters.regions)))
    scope = scoped_snapshots(locations, today)
    if ids:
        scope = scope.where(VendorPerformance.vendor_id.in_(ids))
    query = vendor_scores(monthly_vendors(scope, filters.year or today.year, month, filters.rscs))
    score = query.selected_columns.performance_score
    query = query.order_by(score.asc() if bottom else score.desc(), query.selected_columns.vendor_id)
    return [VendorSummary.model_validate(row) for row in session.execute(query.limit(limit)).mappings()]


def network_vendor_rscs(today: date) -> Select:
    return select(VendorPerformance.rsc_number).where(VendorPerformance.date <= today).distinct()


def allocation_candidates(
    session: Session, category: str, rscs: list[str],
) -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]], set[str]]:
    buyers: dict[str, dict[str, str]] = {}
    officers: dict[str, dict[str, str]] = {}
    roles: set[str] = set()
    owners = permanent_buyers().add_columns(ICTUser.user_name).where(
        ICTUser.category_id == category, UserRSC.rsc_number.in_(rscs),
    )
    for _, rsc, user_id, name in session.execute(owners):
        buyers.setdefault(rsc, {})[user_id] = name

    # Keep the category role even when a particular RSC has no officer.
    mappings = officer_mappings().with_only_columns(
        UserRSC.rsc_number, ICTUser.user_id, ICTUser.user_name, RoleScreen.role_name,
    ).select_from(ICTUser).where(UserCategory.category_id == category).distinct()
    for rsc, user_id, name, role in session.execute(mappings):
        roles.add(role)
        officers.setdefault(rsc, {})[user_id] = name
    return buyers, officers, roles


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
        query = query.where(report.rsc_number.in_(regional_rscs(filters.regions)))
    if filters.month:
        query = query.where(month == filters.month)
    if filters.categories:
        query = query.where(report.category_id.in_(filters.categories))
    if filters.rscs:
        query = query.where(report.rsc_number.in_(filters.rscs))

    ranked = query.subquery()
    return select(aliased(report, ranked)).where(ranked.c.snapshot_rank == 1)
