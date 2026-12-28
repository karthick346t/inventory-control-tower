from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Body, HTTPException, Query, Request
from sqlalchemy.exc import IntegrityError

from app.api.buyer import WorkspaceSession, Instant
from app.features import officer
from app.schemas.buyer import OpenTask
from app.schemas.officer import ExecutionItem, OfficerBatch, OfficerChange, OfficerFilters, OfficerPage, OfficerScope

router = APIRouter(prefix="/officer", tags=["QC/IC"])


@router.get("/scope")
def scope(session: WorkspaceSession, now: Instant) -> OfficerScope:
    return officer.scope(session, now)


@router.get("/worklist")
def worklist(session: WorkspaceSession, now: Instant, filters: Annotated[OfficerFilters, Query()]) -> OfficerPage:
    return officer.worklist(session, now, filters)


@router.get("/tasks/{task_id}")
def details(session: WorkspaceSession, now: Instant, task_id: str) -> OpenTask:
    task = officer.details(session, now, task_id)
    if not task:
        raise HTTPException(404, "Task unavailable")
    return task


@router.post("/review")
def review(session: WorkspaceSession, now: Instant, ids: Annotated[list[str], Body(min_length=1)]) -> list[ExecutionItem]:
    return officer.review(session, now, ids)


def execute(session: WorkspaceSession, request: Request, payload: OfficerChange | OfficerBatch) -> None:
    try:
        officer.execute(session, payload, lambda: datetime.now(request.app.state.business_timezone))
    except IntegrityError as exc:
        raise HTTPException(409, "Task changed. Refresh the worklist.") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/update", status_code=204)
def update(session: WorkspaceSession, request: Request, change: OfficerChange) -> None:
    execute(session, request, change)


@router.post("/bulk-update", status_code=204)
def bulk_update(session: WorkspaceSession, request: Request, batch: OfficerBatch) -> None:
    execute(session, request, batch)
