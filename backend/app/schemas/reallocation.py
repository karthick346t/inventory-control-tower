from datetime import date
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

type Decision = Literal["Approved", "Declined", "Rejected"]
type Status = Literal["Pending"] | Decision


class Profile(BaseModel):
    user_id: str
    name: str
    email: str
    role: str
    categories: dict[str, str]
    rscs: list[str]
    regions: list[str]


class Owner(BaseModel):
    user_id: str
    name: str


class NewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    category_id: str = Field(min_length=1, max_length=50)
    from_date: date
    till_date: date
    reason: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_range(self) -> Self:
        if self.till_date < self.from_date:
            raise ValueError("Till date must be on or after From date")
        return self


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_status: Status
    decision: Decision


class Filters(BaseModel):
    category: list[str] = Field(default_factory=list)
    status: list[Status] = Field(default_factory=list)
    region: list[str] = Field(default_factory=list)


class RequestStatus(BaseModel):
    request_id: str
    action_status: Literal["Pending", "Approved", "Declined"]
    status_label: str


class RequestRow(RequestStatus):
    requester_user_id: str
    responsible_user_id: str
    category_id: str
    category: str
    regions: list[str]
    from_date: date
    till_date: date
    comment: str | None
    can_review: bool
