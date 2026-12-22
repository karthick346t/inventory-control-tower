from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import get_ict_session
from app.features.completed_tasks import AccessDenied
from app.features.vendor_performance import list_vendors
from app.schemas.vendor_performance import VendorFilters, VendorPage

router = APIRouter(tags=["Vendor Performance"])


@router.get("/vendor-performance")
def vendor_performance(
    request: Request,
    response: Response,
    filters: Annotated[VendorFilters, Query()],
    session: Annotated[Session, Depends(get_ict_session)],
) -> VendorPage:
    today = datetime.now(request.app.state.business_timezone).date()
    response.headers["X-Business-Date"] = today.isoformat()
    try:
        return list_vendors(session, filters, today)
    except AccessDenied:
        raise HTTPException(403, "Vendor Performance access denied") from None
    except SQLAlchemyError:
        raise HTTPException(503, "Vendor Performance temporarily unavailable") from None
