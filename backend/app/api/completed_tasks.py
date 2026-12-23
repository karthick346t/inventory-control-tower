from collections.abc import Iterator
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.db.session import get_ict_session
from app.features import completed_tasks
from app.schemas.completed_tasks import TaskDetails, TaskFilters, TaskPage

router = APIRouter(prefix="/completed-tasks", tags=["Completed Tasks"])


def task_session(session: Annotated[Session, Depends(get_ict_session)]) -> Iterator[Session]:
    try:
        yield session
    except completed_tasks.AccessDenied:
        raise HTTPException(403, "Completed Tasks access unavailable") from None
    except SQLAlchemyError:
        raise HTTPException(503, "Completed Tasks temporarily unavailable") from None


@router.get("")
def list_tasks(
    request: Request,
    response: Response,
    filters: Annotated[TaskFilters, Query()],
    session: Annotated[Session, Depends(task_session)],
) -> TaskPage:
    zone = request.app.state.business_timezone
    now = datetime.now(zone)
    today = now.date()
    response.headers["X-Business-Date"] = today.isoformat()
    return completed_tasks.list_tasks(session, filters, today, zone, now)


@router.get("/{task_id}")
def view_task(
    request: Request,
    task_id: Annotated[str, Path(min_length=1, max_length=50)],
    session: Annotated[Session, Depends(task_session)],
    categories: Annotated[list[str] | None, Query()] = None,
) -> TaskDetails:
    zone = request.app.state.business_timezone
    now = datetime.now(zone)
    details = completed_tasks.view_task(session, task_id, now.date(), zone, categories, now)
    if details is None:
        raise HTTPException(404, "Task unavailable")
    return details
