from secrets import token_urlsafe
from time import time
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.api.buyer import Instant
from app.api.dependencies import ICTSession, authenticated_user, check_csrf, cookie_claims
from app.core.config import settings
from app.core.security import LoginLimiter, issue, signing_key
from app.db.session import get_platform_session
from app.features.auth import verify_login
from app.features.reallocation import profile
from app.repositories.access import membership
from app.schemas.auth import CurrentUser, Login, Me, SessionExpiry

router = APIRouter(prefix="/auth", tags=["Authentication"])
limiter = LoginLimiter()
Platform = Annotated[Session, Depends(get_platform_session)]
paths = {
    "access_token": settings.api_prefix,
    "refresh_token": f"{settings.api_prefix}/auth",
    "csrf_token": "/",
}


def set_cookie(response: Response, name: str, value: str, lifetime: int) -> None:
    response.set_cookie(
        name, value, max_age=lifetime, path=paths[name], httponly=name != "csrf_token",
        secure=settings.cookie_secure or settings.app_env != "local", samesite="strict",
    )


def grant_access(response: Response, subject: str, csrf: str, now: int, end: int) -> SessionExpiry:
    expires = min(now + settings.access_minutes * 60, end)
    if expires <= now:
        raise HTTPException(401, "Session expired")
    response.headers["Cache-Control"] = "no-store"
    set_cookie(response, "access_token", issue(subject, "access", csrf, now, expires), expires - now)
    return SessionExpiry(access_expires_at=expires, session_expires_at=end)


@router.post("/login")
def login(form: Login, request: Request, response: Response, session: ICTSession, platform: Platform) -> SessionExpiry:
    # A custom header prevents cross-origin form login before a session exists.
    check_csrf(request, "login")
    if not limiter.allow(request.client.host if request.client else "unknown"):
        raise HTTPException(429, "Too many login attempts")
    signing_key()
    subject = verify_login(platform, session, form)
    if not subject:
        raise HTTPException(401, "Invalid email or password")
    now = int(time())
    end = now + settings.session_hours * 3600
    csrf = token_urlsafe(32)
    set_cookie(response, "refresh_token", issue(subject, "refresh", csrf, now, end), end - now)
    set_cookie(response, "csrf_token", csrf, end - now)
    return grant_access(response, subject, csrf, now, end)


@router.post("/refresh")
def refresh(request: Request, response: Response, session: ICTSession) -> SessionExpiry:
    claims = cookie_claims(request, "refresh")
    if not membership(session, claims["sub"]):
        raise HTTPException(403, "Access unavailable")
    return grant_access(response, claims["sub"], claims["csrf"], int(time()), claims["exp"])


@router.get("/me")
def me(session: ICTSession, platform: Platform, now: Instant,
       user: Annotated[CurrentUser, Depends(authenticated_user)]) -> Me:
    details = profile(session, platform, now.date())
    return Me(**details.model_dump(), role_id=user.role_id, screens=sorted(user.screens),
              permanent_category_id=user.permanent_category_id)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    # Allow browser cleanup even after both tokens have expired.
    csrf = request.cookies.get("csrf_token")
    check_csrf(request, csrf or "logout")
    response.headers["Cache-Control"] = "no-store"
    for name in paths:
        set_cookie(response, name, "", 0)
