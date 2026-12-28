from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, HTTPException, Request, Response
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.security import TokenKind, decode
from app.db.session import get_ict_session
from app.features.access import current_user
from app.schemas.auth import CurrentUser

ICTSession = Annotated[Session, Depends(get_ict_session)]


def check_csrf(request: Request, expected: str) -> None:
    header = request.headers.get("X-CSRF-Token", "").encode()
    if not expected or request.headers.get("Sec-Fetch-Site") == "cross-site" or not compare_digest(header, expected.encode()):
        raise HTTPException(403, "CSRF validation failed")


def cookie_claims(request: Request, kind: TokenKind) -> dict:
    token = request.cookies.get(f"{kind}_token")
    if not token:
        raise HTTPException(401, "Authentication required")
    try:
        claims = decode(token, kind)
    except InvalidTokenError:
        raise HTTPException(401, "Invalid or expired session") from None
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        check_csrf(request, claims["csrf"])
    return claims


def authenticate(request: Request, response: Response, session: ICTSession) -> None:
    response.headers["Cache-Control"] = "no-store"
    session.info["subject"] = cookie_claims(request, "access")["sub"]
    session.info.pop("current_user", None)


def authenticated_user(session: ICTSession, _: Annotated[None, Depends(authenticate)]) -> CurrentUser:
    return current_user(session)
