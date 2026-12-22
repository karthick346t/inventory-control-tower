from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.features.completed_tasks import AccessDenied, development_user
from app.repositories.completed_tasks import assigned_rscs
from app.repositories.vendor_performance import vendor_page
from app.schemas.vendor_performance import VendorFilters, VendorPage


def list_vendors(session: Session, filters: VendorFilters, today: date) -> VendorPage:
    user_id, role = development_user(session, "2")
    if role != "Buyer":
        raise AccessDenied
    previous_month = today.replace(day=1) - timedelta(days=1)
    return vendor_page(
        session, assigned_rscs(user_id), today, filters.year or previous_month.year,
        filters.month or previous_month.month, filters,
    )
