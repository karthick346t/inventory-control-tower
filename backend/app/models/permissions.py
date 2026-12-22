from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import ICTBase


class RoleScreen(ICTBase):
    __tablename__ = "platform_role"
    __table_args__ = (
        CheckConstraint(
            "((role_id >= 100) AND (role_id <= 104))",
            name="platform_role_role_id_check",
        ),
        {"schema": "sobeys"},
    )

    role_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    screen_no: Mapped[str] = mapped_column(String(50), primary_key=True)
    role_name: Mapped[str] = mapped_column(String(100))


class ICTUser(ICTBase):
    __tablename__ = "platform_user"
    __table_args__ = (
        UniqueConstraint("email"),
        CheckConstraint(
            "(role_id = ANY (ARRAY[100, 101, 102, 103, 104]))",
            name="platform_user_role_id_check",
        ),
        {"schema": "sobeys"},
    )

    user_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    role_id: Mapped[int] = mapped_column(Integer)
    category_id: Mapped[str | None] = mapped_column(
        String(50),
        ForeignKey("sobeys.dim_category.category_id"),
    )
    email: Mapped[str] = mapped_column(String(200))
    user_name: Mapped[str] = mapped_column(String(100))


class UserCategory(ICTBase):
    __tablename__ = "platform_user_category_mapping"
    __table_args__ = (
        {"schema": "sobeys"},
    )

    user_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.platform_user.user_id"),
        primary_key=True,
    )
    category_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.dim_category.category_id"),
        primary_key=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=false())


class UserRSC(ICTBase):
    __tablename__ = "platform_user_rsc_mapping"
    __table_args__ = (
        Index("idx_rsc_map_rsc", "rsc_number"),
        {"schema": "sobeys"},
    )

    user_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.platform_user.user_id"),
        primary_key=True,
    )
    rsc_number: Mapped[str] = mapped_column(String(50), primary_key=True)
    region: Mapped[str] = mapped_column(String(100))
