from sqlalchemy.orm import Session

from app.repositories.access import membership
from app.schemas.auth import CurrentUser, Screen


OFFICER_ROLES = frozenset({"QC Officer", "IC Officer"})
TASK_ROLES = OFFICER_ROLES | {"Buyer"}


class AccessDenied(Exception):
    pass


def current_user(session: Session) -> CurrentUser:
    # Resolve lazily so a write workflow owns the transaction from its first query.
    subject = session.info.get("subject")
    if not subject:
        raise AccessDenied
    user = session.info.get("current_user")
    if user is None or user.user_id != subject:
        user = membership(session, subject)
        if user is None:
            raise AccessDenied
        session.info["current_user"] = user
    return user


def require_screen(session: Session, screen: Screen) -> CurrentUser:
    user = current_user(session)
    if screen not in user.screens:
        raise AccessDenied
    return user


def buyer_id(session: Session, screen: Screen = Screen.BUYER) -> str:
    user = require_screen(session, screen)
    if user.role != "Buyer":
        raise AccessDenied
    return user.user_id


def notification_user(session: Session) -> str:
    user = current_user(session)
    if user.role not in TASK_ROLES:
        raise AccessDenied
    return user.user_id
