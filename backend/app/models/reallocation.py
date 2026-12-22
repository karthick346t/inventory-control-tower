from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import ICTBase


class ReallocationRequest(ICTBase):
    __tablename__ = "platform_reallocation_request"
    __table_args__ = (
        CheckConstraint(
            "(till_date >= from_date)",
            name="chk_access_date_range",
        ),
        {"schema": "sobeys"},
    )

    request_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    requester_user_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.platform_user.user_id"),
    )
    responsible_user_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.platform_user.user_id"),
    )
    category_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.dim_category.category_id"),
    )
    from_date: Mapped[date] = mapped_column(Date)
    till_date: Mapped[date] = mapped_column(Date)
    action_status: Mapped[str] = mapped_column(String(20))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    comments: Mapped[str | None] = mapped_column(String(200))
