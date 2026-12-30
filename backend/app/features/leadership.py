from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.inventory_config import inventory_rules
from app.features.access import require_screen
from app.schemas.auth import Screen
from app.repositories.leadership import allocation_candidates, filter_options, latest_snapshots, network_vendor_rscs
from app.repositories.vendor_performance import vendor_page
from app.rules.leadership import default_period, rank_rscs, summarize_year
from app.schemas.leadership import CurrentAllocation, FilterOptions, Insights, LeadershipFilters, RankingFilters, RSCPerformance
from app.schemas.vendor_performance import VendorFilters, VendorPage


def options(session: Session, today: date) -> FilterOptions:
    require_screen(session, Screen.LEADERSHIP)
    result = filter_options(session, today)
    result.default_year, result.default_month = default_period(today, result.periods)
    return result


def vendors(session: Session, filters: VendorFilters, today: date) -> VendorPage:
    require_screen(session, Screen.LEADERSHIP)
    previous = today.replace(day=1) - timedelta(days=1)
    return vendor_page(
        session, network_vendor_rscs(today), today,
        filters.year or previous.year, filters.month or previous.month, filters,
    )


def insights(session: Session, filters: LeadershipFilters, today: date) -> Insights:
    require_screen(session, Screen.LEADERSHIP)
    # The trend spans the selected year even when the cards show one month.
    annual = filters.model_copy(update={"month": None})
    rows = list(session.scalars(latest_snapshots(today, annual)))
    return summarize_year(rows, filters.year or today.year, filters.month)


def _unique_name(candidates: dict[str, str]) -> str | None:
    return next(iter(candidates.values())) if len(candidates) == 1 else None


def rsc_performance(session: Session, filters: RankingFilters, today: date) -> RSCPerformance:
    require_screen(session, Screen.LEADERSHIP)
    rows = list(session.scalars(latest_snapshots(today, filters)))
    records = rank_rscs(rows, filters.ranking, filters.count)
    if records and len(filters.categories) == 1:
        buyers, officers, roles = allocation_candidates(
            session, filters.categories[0], [row.rsc_number for row in records],
        )
        role = next(iter(roles)) if len(roles) == 1 else None
        for row in records:
            row.allocation = CurrentAllocation(
                buyer=_unique_name(buyers.get(row.rsc_number, {})),
                officer_role=role,
                officer=_unique_name(officers.get(row.rsc_number, {})) if role else None,
            )

    thresholds = inventory_rules.reporting_defaults
    return RSCPerformance(
        recovery_medium_pct=thresholds.recovery_medium_pct,
        recovery_high_pct=thresholds.recovery_high_pct,
        shrink_low_max_pct=100 - thresholds.recovery_high_pct,
        shrink_medium_max_pct=100 - thresholds.recovery_medium_pct,
        year=filters.year or today.year, month=filters.month,
        as_of=max((row.report_date for row in rows), default=None),
        records=records,
    )
