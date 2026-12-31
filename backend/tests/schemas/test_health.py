import pytest
from pydantic import ValidationError

from app.schemas.health import HealthResponse


def test_liveness_requires_healthy_status() -> None:
    with pytest.raises(ValidationError):
        HealthResponse(application="ICT", version="1", status="degraded")
