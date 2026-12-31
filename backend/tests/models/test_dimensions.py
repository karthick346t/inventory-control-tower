import pytest

from app.models import Article


def test_article_category_reference() -> None:
    (category,) = Article.__table__.c.category_id.foreign_keys
    assert category.target_fullname == "sobeys.dim_category.category_id"
