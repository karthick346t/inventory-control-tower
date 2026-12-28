from sqlalchemy.orm import Session

from app.core.security import password_matches
from app.repositories.access import credentials, membership
from app.schemas.auth import Login


def verify_login(platform: Session, ict: Session, form: Login) -> str | None:
    account = credentials(platform, form.email)
    if not password_matches(account[1] if account else None, form.password.get_secret_value()):
        return None
    if account and membership(ict, account[0]):
        return account[0]
    return None
