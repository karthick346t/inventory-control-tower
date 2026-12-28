from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.features.access import require_screen
from app.schemas.auth import Screen
from app.repositories.leadership import filter_options, latest_snapshots, network_vendor_rscs
from app.repositories.vendor_performance import vendor_page
from app.rules.leadership import rank_rscs, summarize_year
from app.schemas.leadership import FilterOptions, Insights, LeadershipFilters, RankingFilters, RSCPerformance
from app.schemas.vendor_performance import VendorFilters, VendorPage


def options(session: Session, today: date) -> FilterOptions:
    require_screen(session, Screen.LEADERSHIP)
    return filter_options(session, today)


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


def rsc_performance(session: Session, filters: RankingFilters, today: date) -> RSCPerformance:
    require_screen(session, Screen.LEADERSHIP)
    rows = list(session.scalars(latest_snapshots(today, filters)))
    return RSCPerformance(
        year=filters.year or today.year, month=filters.month,
        as_of=max((row.report_date for row in rows), default=None),
        records=rank_rscs(rows, filters.ranking, filters.count),
    )
