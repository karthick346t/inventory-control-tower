import pytest
from pydantic import ValidationError

from app.schemas.auth import Login


def test_reject_client_supplied_role() -> None:
    with pytest.raises(ValidationError):
        Login(email="test@example.test", password="synthetic", role_id=104)
