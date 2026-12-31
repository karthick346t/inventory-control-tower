from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import get_ict_session
from app.features import leadership, leadership_assistant
from app.schemas.leadership import AssistantAnswer, AssistantQuestion
from app.schemas.leadership import FilterOptions, Insights, LeadershipFilters, RankingFilters, RSCPerformance
from app.schemas.vendor_performance import VendorFilters, VendorPage

router = APIRouter(prefix="/leadership", tags=["Leadership"])


def reporting_session(session: Annotated[Session, Depends(get_ict_session)]) -> Iterator[Session]:
    try:
        yield session
    except SQLAlchemyError:
        raise HTTPException(503, "Leadership temporarily unavailable") from None


@router.post("/assistant")
async def assistant(
    request: Request,
    question: AssistantQuestion,
    session: Annotated[Session, Depends(reporting_session)],
) -> AssistantAnswer:
    today = datetime.now(request.app.state.business_timezone).date()
    return await leadership_assistant.answer(session, today, question)


@router.get("/options")
def options(
    request: Request,
    response: Response,
    session: Annotated[Session, Depends(reporting_session)],
) -> FilterOptions:
    today = datetime.now(request.app.state.business_timezone).date()
    response.headers["X-Business-Date"] = today.isoformat()
    return leadership.options(session, today)


@router.get("/vendor-performance")
def vendors(
    request: Request,
    filters: Annotated[VendorFilters, Query()],
    session: Annotated[Session, Depends(reporting_session)],
) -> VendorPage:
    return leadership.vendors(session, filters, datetime.now(request.app.state.business_timezone).date())


@router.get("/insights")
def insights(
    request: Request,
    response: Response,
    filters: Annotated[LeadershipFilters, Query()],
    session: Annotated[Session, Depends(reporting_session)],
) -> Insights:
    today = datetime.now(request.app.state.business_timezone).date()
    response.headers["X-Business-Date"] = today.isoformat()
    return leadership.insights(session, filters, today)


@router.get("/rsc-performance")
def rsc_performance(
    request: Request,
    response: Response,
    filters: Annotated[RankingFilters, Query()],
    session: Annotated[Session, Depends(reporting_session)],
) -> RSCPerformance:
    today = datetime.now(request.app.state.business_timezone).date()
    response.headers["X-Business-Date"] = today.isoformat()
    return leadership.rsc_performance(session, filters, today)
