from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import get_ict_session
from app.features import buyer
from app.features.completed_tasks import AccessDenied
from app.schemas.buyer import (
    BuyerInsights, OpenTask, ReviewRequest, Scope, TaskChanges, TaskReview, Worklist, WorklistFilters,
)

router = APIRouter(prefix="/buyer", tags=["Buyer"])


def buyer_session(session: Annotated[Session, Depends(get_ict_session)]) -> Iterator[Session]:
    try:
        yield session
    except buyer.TaskConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except AccessDenied:
        raise HTTPException(403, "Buyer access unavailable") from None
    except SQLAlchemyError:
        raise HTTPException(503, "Buyer reporting temporarily unavailable") from None


def business_instant(request: Request, response: Response) -> datetime:
    now = datetime.now(request.app.state.business_timezone)
    response.headers["X-Business-Date"] = now.date().isoformat()
    response.headers["Cache-Control"] = "no-store"
    return now


BuyerSession = Annotated[Session, Depends(buyer_session)]
Instant = Annotated[datetime, Depends(business_instant)]


@router.get("/categories")
def categories(session: BuyerSession, now: Instant) -> dict[str, str]:
    return buyer.categories(session, now)


@router.get("/insights")
def insights(session: BuyerSession, now: Instant, filters: Annotated[Scope, Query()]) -> BuyerInsights:
    return buyer.insights(session, now, filters)


@router.get("/inventory-action")
def worklist(session: BuyerSession, now: Instant, filters: Annotated[WorklistFilters, Query()]) -> Worklist:
    return buyer.worklist(session, now, filters)


@router.get("/tasks/{task_id}")
def details(
    session: BuyerSession, now: Instant, task_id: Annotated[str, Path(min_length=1, max_length=50)],
    categories: Annotated[list[str] | None, Query()] = None,
) -> OpenTask:
    task = buyer.details(session, now, task_id, categories or [])
    if task is None:
        raise HTTPException(404, "Task unavailable")
    return task


@router.post("/review")
def review(session: BuyerSession, now: Instant, selection: ReviewRequest) -> TaskReview:
    return buyer.review(session, now, selection)


@router.post("/task-changes", status_code=204)
def save_changes(session: BuyerSession, request: Request, batch: TaskChanges) -> None:
    try:
        buyer.save_changes(session, batch, lambda: datetime.now(request.app.state.business_timezone))
    except IntegrityError as exc:
        raise HTTPException(409, "Task could not be saved. Refresh and review it again.") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
