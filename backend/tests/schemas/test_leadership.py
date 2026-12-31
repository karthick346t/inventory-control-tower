import pytest
from pydantic import ValidationError

from app.schemas.leadership import RankingFilters


def test_reject_empty_ranking() -> None:
    with pytest.raises(ValidationError):
        RankingFilters(count=0)
