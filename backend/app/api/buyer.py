from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import get_ict_session
from app.features import ai_feedback, buyer, buyer_reasoning
from app.schemas.buyer import (
    BuyerFeedback, BuyerInsights, BuyerReasoning, OpenTask, ReasoningRequest, ReviewRequest,
    Scope, TaskChanges, TaskReview, Worklist, WorklistFilters,
)

router = APIRouter(prefix="/buyer", tags=["Buyer"])


def workspace_session(session: Annotated[Session, Depends(get_ict_session)]) -> Iterator[Session]:
    try:
        yield session
    except buyer.TaskConflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except SQLAlchemyError:
        raise HTTPException(503, "Inventory temporarily unavailable") from None


def business_instant(request: Request, response: Response) -> datetime:
    now = datetime.now(request.app.state.business_timezone)
    response.headers["X-Business-Date"] = now.date().isoformat()
    response.headers["Cache-Control"] = "no-store"
    return now


WorkspaceSession = Annotated[Session, Depends(workspace_session)]
Instant = Annotated[datetime, Depends(business_instant)]


@router.get("/categories")
def categories(session: WorkspaceSession, now: Instant) -> dict[str, str]:
    return buyer.categories(session, now)


@router.get("/insights")
def insights(session: WorkspaceSession, now: Instant, filters: Annotated[Scope, Query()]) -> BuyerInsights:
    return buyer.insights(session, now, filters)


@router.get("/inventory-action")
def worklist(session: WorkspaceSession, now: Instant, filters: Annotated[WorklistFilters, Query()]) -> Worklist:
    return buyer.worklist(session, now, filters)


@router.get("/tasks/{task_id}")
def details(
    session: WorkspaceSession, now: Instant, task_id: Annotated[str, Path(min_length=1, max_length=50)],
    categories: Annotated[list[str] | None, Query()] = None,
) -> OpenTask:
    task = buyer.details(session, now, task_id, categories or [])
    if task is None:
        raise HTTPException(404, "Task unavailable")
    return task


@router.post("/review")
def review(session: WorkspaceSession, now: Instant, selection: ReviewRequest) -> TaskReview:
    return buyer.review(session, now, selection)


@router.post("/reasoning")
async def reasoning(session: WorkspaceSession, now: Instant, selection: ReasoningRequest) -> BuyerReasoning:
    return await buyer_reasoning.explain(session, now, selection)


@router.post("/feedback", status_code=204)
def feedback(session: WorkspaceSession, now: Instant, submission: BuyerFeedback) -> None:
    ai_feedback.submit_feedback(session, now, submission)


@router.post("/task-changes", status_code=204)
def save_changes(session: WorkspaceSession, request: Request, batch: TaskChanges) -> None:
    try:
        buyer.save_changes(session, batch, lambda: datetime.now(request.app.state.business_timezone))
    except IntegrityError as exc:
        raise HTTPException(409, "Task could not be saved. Refresh and review it again.") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
