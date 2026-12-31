from calendar import monthrange
from datetime import date

from sqlalchemy import Select, extract, func, select
from sqlalchemy.orm import Session

from app.models import Vendor, VendorPerformance
from app.repositories.reporting import snapshot_rank
from app.repositories.search import search_priority
from app.rules.vendor_performance import performance_score
from app.schemas.vendor_performance import VendorFilters, VendorPage, VendorSummary


def scoped_snapshots(rsc_scope: Select, today: date) -> Select:
    report = VendorPerformance
    return (
        select(report.vendor_id, Vendor.vendor_name)
        .join(Vendor, Vendor.vendor_id == report.vendor_id)
        .where(
            report.rsc_number.in_(rsc_scope),
            report.date <= today,
        )
    )


def monthly_vendors(scope: Select, year: int, month: int, rscs: list[str]) -> Select:
    report = VendorPerformance
    query = scope.where(report.date.between(
        date(year, month, 1), date(year, month, monthrange(year, month)[1])
    ))
    if rscs:
        query = query.where(report.rsc_number.in_(rscs))
    return query


def vendor_scores(query: Select) -> Select:
    report = VendorPerformance
    # The query already covers one calendar month. Each RSC may report on a different day.
    ranked = query.add_columns(
        report.total_po, report.on_time_delivery_pct, report.dump_pct,
        report.donate_pct, report.vendor_return_pct,
        snapshot_rank(report.date, report.vendor_id, report.rsc_number),
    ).subquery().c

    # Temporary equal weighting until snapshot denominators are available.
    grouped = (
        select(
            ranked.vendor_id, ranked.vendor_name,
            func.sum(ranked.total_po).label("total_po"),
            func.avg(ranked.on_time_delivery_pct).label("on_time_delivery_pct"),
            func.avg(ranked.dump_pct).label("dump_pct"),
            func.avg(ranked.donate_pct).label("donate_pct"),
            func.avg(ranked.vendor_return_pct).label("vendor_return_pct"),
        )
        .where(ranked.snapshot_rank == 1)
        .group_by(ranked.vendor_id, ranked.vendor_name)
        .subquery()
    )
    metrics = grouped.c
    score = performance_score(
        metrics.on_time_delivery_pct, metrics.vendor_return_pct, metrics.donate_pct, metrics.dump_pct,
    ).label("performance_score")
    return select(grouped, score)


def vendor_page(
    session: Session, rsc_scope: Select, today: date, year: int, month: int, filters: VendorFilters
) -> VendorPage:
    scope = scoped_snapshots(rsc_scope, today)
    years = scope.with_only_columns(extract("year", VendorPerformance.date)).distinct()
    query = monthly_vendors(scope, year, month, filters.rscs)
    page = vendor_scores(query)
    metrics = page.selected_columns
    relevance = []
    if filters.vendor_search:
        priority = search_priority(session, query, filters.vendor_search, metrics.vendor_id, partial_names=True)
        page = page.where(priority.is_not(None))
        relevance.append(priority)
    total = session.scalar(select(func.count()).select_from(page.subquery()))
    column = metrics[filters.sort_by]
    order = column.asc() if filters.sort_order == "asc" else column.desc()
    page = page.order_by(
        *relevance, order, metrics.vendor_id
    ).offset((filters.page - 1) * filters.page_size).limit(filters.page_size)
    return VendorPage(
        records=[VendorSummary.model_validate(row) for row in session.execute(page).mappings()],
        total=total, page=filters.page, page_size=filters.page_size,
        year=year, month=month,
        year_options=sorted((int(value) for value in session.scalars(years)), reverse=True),
        rsc_options=sorted(session.scalars(rsc_scope)),
    )
