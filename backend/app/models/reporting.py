from datetime import date
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    desc,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import ICTBase


class LeadershipSnapshot(ICTBase):
    __tablename__ = "fact_leadership"
    __table_args__ = (
        Index("idx_leadership_recent", "rsc_number", desc("report_date")),
        {"schema": "sobeys"},
    )

    report_date: Mapped[date] = mapped_column(Date, primary_key=True)
    rsc_number: Mapped[str] = mapped_column(String(50), primary_key=True)
    category_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.dim_category.category_id"),
        primary_key=True,
    )
    low_inventory_value: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    medium_inventory_value: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    high_inventory_value: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    value_recovered: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    value_lost: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    markdown_recovered: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    markdown_lost: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    donate_lost: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    dump_lost: Mapped[Decimal] = mapped_column(Numeric(15, 2))
    vendor_return_recovered: Mapped[Decimal] = mapped_column(Numeric(15, 2))


class VendorPerformance(ICTBase):
    __tablename__ = "fact_vendor_performance"
    __table_args__ = (
        CheckConstraint(
            "((donate_pct >= 0) AND (donate_pct <= 100))",
            name="fact_vendor_performance_donate_pct_check",
        ),
        CheckConstraint(
            "((dump_pct >= 0) AND (dump_pct <= 100))",
            name="fact_vendor_performance_dump_pct_check",
        ),
        CheckConstraint(
            "((on_time_delivery_pct >= 0) AND (on_time_delivery_pct <= 100))",
            name="fact_vendor_performance_on_time_delivery_pct_check",
        ),
        CheckConstraint(
            "((performance_score >= 0) AND (performance_score <= 100))",
            name="fact_vendor_performance_performance_score_check",
        ),
        CheckConstraint(
            "(total_po >= 0)",
            name="fact_vendor_performance_total_po_check",
        ),
        CheckConstraint(
            "((vendor_return_pct >= 0) AND (vendor_return_pct <= 100))",
            name="fact_vendor_performance_vendor_return_pct_check",
        ),
        Index("idx_vendor_recent", "rsc_number", desc("date")),
        {"schema": "sobeys"},
    )

    vendor_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.dim_vendor.vendor_id"),
        primary_key=True,
    )
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    rsc_number: Mapped[str] = mapped_column(String(50), primary_key=True)
    on_time_delivery_pct: Mapped[int] = mapped_column(Integer)
    dump_pct: Mapped[int] = mapped_column(Integer)
    donate_pct: Mapped[int] = mapped_column(Integer)
    vendor_return_pct: Mapped[int] = mapped_column(Integer)
    performance_score: Mapped[int] = mapped_column(Integer)
    total_po: Mapped[int] = mapped_column(Integer)
