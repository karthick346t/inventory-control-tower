from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    desc,
    false,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import ICTBase
from app.models.tasks import TaskVersion


class TaskLog(ICTBase):
    __tablename__ = "platform_task_log"
    __table_args__ = (
        CheckConstraint(
            "((action_details >= 0) AND (action_details <= 100))",
            name="platform_task_log_action_details_check",
        ),
        CheckConstraint(
            "((action_type)::text = ANY ((ARRAY['Markdown'::character varying, "
            "'Vendor Return'::character varying, "
            "'Donate'::character varying, "
            "'Dump'::character varying])::text[]))",
            name="platform_task_log_action_type_check",
        ),
        CheckConstraint(
            "((alert_type)::text = ANY ((ARRAY['Low'::character varying, "
            "'Medium'::character varying, "
            "'High'::character varying])::text[]))",
            name="platform_task_log_alert_type_check",
        ),
        CheckConstraint(
            "(inventory_cost >= (0)::numeric)",
            name="platform_task_log_inventory_cost_check",
        ),
        CheckConstraint(
            "(qty >= 0)",
            name="platform_task_log_qty_check",
        ),
        CheckConstraint(
            "((status)::text = ANY ((ARRAY['Pending'::character varying, "
            "'Assigned'::character varying, "
            "'In Progress'::character varying, "
            "'Completed'::character varying])::text[]))",
            name="platform_task_log_status_check",
        ),
        UniqueConstraint("task_id", "updated_at", name="platform_task_log_version_key"),
        {"schema": "sobeys"},
    )

    log_id: Mapped[str] = mapped_column(
        String(50), primary_key=True, server_default=text("'LOG-' || gen_random_uuid()::text"),
    )
    task_id: Mapped[str] = mapped_column(String(50))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    rsc_number_article_id__po_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.fact_purchase_order.rsc_number_article_id__po_id"),
    )
    buyer_user_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.platform_user.user_id"),
    )
    officer_user_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.platform_user.user_id"),
    )
    executed_user_id: Mapped[str | None] = mapped_column(
        String(50),
        ForeignKey("sobeys.platform_user.user_id"),
    )
    article_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.dim_article.article_id"),
    )
    rsc_number: Mapped[str] = mapped_column(String(50))
    po_id: Mapped[str] = mapped_column(String(50))
    alert_type: Mapped[str] = mapped_column(String(50))
    action_type: Mapped[str | None] = mapped_column(String(50))
    action_details: Mapped[int | None] = mapped_column(Integer)
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20))
    comment: Mapped[str | None] = mapped_column(String(500))
    qty: Mapped[int] = mapped_column(Integer)
    inventory_cost: Mapped[Decimal] = mapped_column(Numeric(15, 2))


class Notification(ICTBase):
    __tablename__ = "platform_notification"
    __table_args__ = (
        ForeignKeyConstraint(
            ["task_id", "task_updated_at"],
            ["sobeys.fact_task.task_id", "sobeys.fact_task.updated_at"],
            name="fk_notification_task_version",
        ),
        Index("idx_notif_user_unread", "recipient_user_id", "is_read", desc("created_at")),
        {"schema": "sobeys"},
    )

    notification_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    recipient_user_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.platform_user.user_id"),
    )
    sender_user_id: Mapped[str | None] = mapped_column(
        String(50),
        ForeignKey("sobeys.platform_user.user_id"),
    )
    task_id: Mapped[str | None] = mapped_column(String(50))
    task_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notification_type: Mapped[str | None] = mapped_column(String(50))
    article_name: Mapped[str | None] = mapped_column(String(200))
    message: Mapped[str | None] = mapped_column(String(500))
    is_read: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    task_version: Mapped[TaskVersion | None] = relationship()
