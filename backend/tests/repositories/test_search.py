import pytest

from app.models import Article
from tests.fixtures.buyer import BuyerFixture


def test_typo_in_hyphenated_article(buyer_data: BuyerFixture) -> None:
    buyer_data.session.get(Article, "X").article_description = "Turkey-free Beef Meatballs"
    buyer_data.line("a")
    buyer_data.version("a")
    assert buyer_data.page(search="turkey").total == 1
    assert buyer_data.page(search="tarkey", rscs=["A"]).total == 1
    assert buyer_data.page(search="tarkey", rscs=["B"]).total == 0
    assert buyer_data.page(search="tarkzz").total == 0
