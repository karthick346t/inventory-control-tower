import pytest
from pydantic import ValidationError

from app.core.config import Settings, settings


@pytest.mark.parametrize("field,value", (("access_minutes", 31), ("session_hours", 9)))
def test_session_lifetimes_cannot_exceed_limits(field: str, value: int) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **(settings.model_dump() | {field: value}))
