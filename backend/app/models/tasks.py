from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    desc,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import ICTBase
from app.models.permissions import ICTUser
from app.models.purchase_orders import PurchaseOrder


class TaskVersion(ICTBase):
    __tablename__ = "fact_task"
    __table_args__ = (
        CheckConstraint(
            "((action_details >= 0) AND (action_details <= 100))",
            name="fact_task_action_details_check",
        ),
        CheckConstraint(
            "((action_type)::text = ANY ((ARRAY['Markdown'::character varying, "
            "'Vendor Return'::character varying, "
            "'Donate'::character varying, "
            "'Dump'::character varying])::text[]))",
            name="fact_task_action_type_check",
        ),
        CheckConstraint(
            "((alert_type)::text = ANY ((ARRAY['Low'::character varying, "
            "'Medium'::character varying, "
            "'High'::character varying])::text[]))",
            name="fact_task_alert_type_check",
        ),
        CheckConstraint(
            "(inventory_cost >= (0)::numeric)",
            name="fact_task_inventory_cost_check",
        ),
        CheckConstraint(
            "(qty >= 0)",
            name="fact_task_qty_check",
        ),
        CheckConstraint(
            "((status)::text = ANY ((ARRAY['Pending'::character varying, "
            "'Assigned'::character varying, "
            "'In Progress'::character varying, "
            "'Completed'::character varying])::text[]))",
            name="fact_task_status_check",
        ),
        Index("idx_task_po", "rsc_number_article_id__po_id"),
        Index("idx_task_latest", "task_id", desc("updated_at")),
        Index("idx_task_rsc_status", "rsc_number", "status", desc("updated_at")),
        {"schema": "sobeys"},
    )

    task_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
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

    purchase_order: Mapped[PurchaseOrder] = relationship()
    buyer: Mapped[ICTUser] = relationship(foreign_keys=[buyer_user_id])
    officer: Mapped[ICTUser] = relationship(foreign_keys=[officer_user_id])
    executor: Mapped[ICTUser | None] = relationship(foreign_keys=[executed_user_id])
