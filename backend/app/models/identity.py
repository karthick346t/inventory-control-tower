from sqlalchemy import CheckConstraint, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import PlatformBase


class UserMaster(PlatformBase):
    __tablename__ = "user_master"
    __table_args__ = (
        UniqueConstraint("email"),
        CheckConstraint(
            "((password_hash)::text ~~ '$argon2id$%'::text)",
            name="user_master_password_hash_check",
        ),
        {"schema": "sobeys"},
    )

    user_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    user_name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(255))
