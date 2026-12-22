from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import ICTBase


class Category(ICTBase):
    __tablename__ = "dim_category"
    __table_args__ = (
        UniqueConstraint("category_name"),
        {"schema": "sobeys"},
    )

    category_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    category_name: Mapped[str] = mapped_column(String(100))


class Article(ICTBase):
    __tablename__ = "dim_article"
    __table_args__ = (
        {"schema": "sobeys"},
    )

    article_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    category_id: Mapped[str] = mapped_column(
        String(50),
        ForeignKey("sobeys.dim_category.category_id"),
    )
    article_description: Mapped[str] = mapped_column(String(500))
    brand_label: Mapped[str | None] = mapped_column(String(100))


class Vendor(ICTBase):
    __tablename__ = "dim_vendor"
    __table_args__ = (
        {"schema": "sobeys"},
    )

    vendor_id: Mapped[str] = mapped_column(String(50), primary_key=True)
    vendor_name: Mapped[str] = mapped_column(String(200))
