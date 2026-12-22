from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import ICTBase


class PurchaseOrder(ICTBase):
    __tablename__ = "fact_purchase_order"
    __table_args__ = (
        CheckConstraint(
            "(code_date >= stop_sell_date)",
            name="chk_code_after_stop_sell",
        ),
        CheckConstraint(
            "(qty <= qty_received)",
            name="chk_remaining_not_more_than_received",
        ),
        CheckConstraint(
            "((qty <> 0) OR (inventory_cost = (0)::numeric))",
            name="chk_zero_qty_zero_cost",
        ),
        CheckConstraint(
            "(inventory_cost >= (0)::numeric)",
            name="fact_purchase_order_inventory_cost_check",
        ),
        CheckConstraint(
            "(qty >= 0)",
            name="fact_purchase_order_qty_check",
        ),
        CheckConstraint(
            "(qty_received > 0)",
            name="fact_purchase_order_qty_received_check",
        ),
        Index("idx_po_rsc_article", "rsc_number", "article_id"),
        Index("idx_po_received", "po_date_received"),
        Index("idx_po_vendor", "vendor_id"),
        {"schema": "sobeys"},
    )

    rsc_number_article_id__po_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    rsc_number: Mapped[str] = mapped_column(String(50))
    article_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.dim_article.article_id"),
    )
    vendor_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.dim_vendor.vendor_id"),
    )
    po_id: Mapped[str] = mapped_column(String(50))
    location: Mapped[str] = mapped_column(String(20))
    qty: Mapped[int] = mapped_column(Integer)
    qty_received: Mapped[int] = mapped_column(Integer)
    inventory_cost: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    po_scheduled_date: Mapped[date] = mapped_column(Date)
    po_date_received: Mapped[date] = mapped_column(Date)
    vendor_return_allowed: Mapped[bool] = mapped_column(Boolean)
    stop_sell_date: Mapped[date] = mapped_column(Date)
    code_date: Mapped[date] = mapped_column(Date)
