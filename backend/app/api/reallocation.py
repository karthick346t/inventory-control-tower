from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.buyer import Instant
from app.db.session import get_ict_session, get_platform_session
from app.features import reallocation
from app.schemas.reallocation import (
    Filters, NewRequest, Owner, Profile, RequestRow, RequestStatus, Review,
)

router = APIRouter(tags=["Profile and reallocation"])


def workspace(session: Annotated[Session, Depends(get_ict_session)]) -> Iterator[Session]:
    try:
        yield session
    except reallocation.Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except LookupError:
        raise HTTPException(404, "Request not found") from None
    except SQLAlchemyError:
        raise HTTPException(503, "Reallocation temporarily unavailable") from None


Workspace = Annotated[Session, Depends(workspace)]
Platform = Annotated[Session, Depends(get_platform_session)]


@router.get("/profile")
def profile(session: Workspace, platform: Platform, now: Instant) -> Profile:
    return reallocation.profile(session, platform, now.date())


@router.get("/reallocations/categories")
def categories(session: Workspace, now: Instant) -> dict[str, str]:
    return reallocation.categories(session)


@router.get("/reallocations/categories/{category_id}/owner")
def owner(category_id: str, session: Workspace, platform: Platform, now: Instant) -> Owner:
    return reallocation.lookup(session, platform, category_id)


@router.post("/reallocations", status_code=201)
def submit(form: NewRequest, session: Workspace, platform: Platform, now: Instant) -> RequestStatus:
    return reallocation.submit(session, platform, form, now)


@router.get("/admin/reallocations")
def listing(session: Workspace, now: Instant, filters: Annotated[Filters, Query()]) -> list[RequestRow]:
    return reallocation.listing(session, filters, now.date())


@router.patch("/admin/reallocations/{request_id}")
def review(request_id: str, form: Review, session: Workspace, now: Instant) -> RequestStatus:
    return reallocation.review(session, request_id, form, now)
