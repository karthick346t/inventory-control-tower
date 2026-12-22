from calendar import monthrange
from datetime import date

from sqlalchemy import Select, extract, func, or_, select
from sqlalchemy.orm import Session

from app.models import Vendor, VendorPerformance
from app.repositories.reporting import snapshot_rank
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


def vendor_page(
    session: Session, rsc_scope: Select, today: date, year: int, month: int, filters: VendorFilters
) -> VendorPage:
    report = VendorPerformance
    scope = scoped_snapshots(rsc_scope, today)
    years = scope.with_only_columns(extract("year", report.date)).distinct()
    query = scope.where(report.date.between(
        date(year, month, 1), date(year, month, monthrange(year, month)[1])
    ))
    if filters.rscs:
        query = query.where(report.rsc_number.in_(filters.rscs))
    if filters.vendor_search:
        query = query.where(or_(
            report.vendor_id.icontains(filters.vendor_search, autoescape=True),
            Vendor.vendor_name.icontains(filters.vendor_search, autoescape=True),
        ))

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
    score = (
        (metrics.on_time_delivery_pct + (100 - metrics.vendor_return_pct)
         + (100 - metrics.dump_pct) + (100 - metrics.donate_pct)) / 4
    ).label("performance_score")
    total = session.scalar(select(func.count()).select_from(grouped))
    score_order = score.asc() if filters.sort_order == "asc" else score.desc()
    page = select(grouped, score).order_by(
        score_order, metrics.vendor_id
    ).offset((filters.page - 1) * filters.page_size).limit(filters.page_size)
    return VendorPage(
        records=[VendorSummary.model_validate(row) for row in session.execute(page).mappings()],
        total=total, page=filters.page, page_size=filters.page_size,
        year=year, month=month,
        year_options=sorted((int(value) for value in session.scalars(years)), reverse=True),
        rsc_options=sorted(session.scalars(rsc_scope)),
    )
