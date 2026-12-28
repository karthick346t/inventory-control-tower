from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.schemas.reallocation import Profile


class Screen(StrEnum):
    BUYER = "1"
    VENDORS = "2"
    COMPLETED = "3"
    OFFICER = "4"
    LEADERSHIP = "5"
    ADMIN = "6"


class CurrentUser(BaseModel):
    model_config = ConfigDict(frozen=True)

    user_id: str
    role_id: int
    role: str
    permanent_category_id: str | None
    screens: frozenset[str]


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    email: str = Field(min_length=1, max_length=200)
    password: SecretStr = Field(min_length=1, max_length=1024)


class Me(Profile):
    role_id: int
    permanent_category_id: str | None
    screens: list[str]


class SessionExpiry(BaseModel):
    access_expires_at: int
    session_expires_at: int
