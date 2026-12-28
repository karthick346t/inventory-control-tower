from datetime import date
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.schemas.buyer import Deadline, WorkItem, WorklistFilters

OfficerStatus = Literal["Assigned", "In Progress"]


class OfficerFilters(WorklistFilters):
    statuses: list[OfficerStatus] = Field(default_factory=list)
    due_date: date | None = None


class OfficerScope(BaseModel):
    categories: dict[str, str]
    rscs: list[str]


class OfficerPage(BaseModel):
    records: list[WorkItem]
    vendors: dict[str, str]
    eligible: dict[str, OfficerStatus]
    deadlines: dict[str, Deadline | None]
    total: int
    page: int
    page_size: int


class OfficerChange(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    task_id: str = Field(min_length=1, max_length=50)
    updated_at: AwareDatetime
    status: OfficerStatus
    target: Literal["In Progress", "Completed"]
    comment: str | None = Field(None, max_length=500)


class OfficerBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: list[OfficerChange] = Field(min_length=1)

    @model_validator(mode="after")
    def check_selection(self) -> Self:
        if len({row.task_id for row in self.changes}) != len(self.changes):
            raise ValueError("Duplicate task IDs")
        if len({row.status for row in self.changes}) != 1:
            raise ValueError("Select tasks with the same status")
        if any(row.target == row.status for row in self.changes):
            raise ValueError("Comment-only updates require individual submission")
        return self


class ExecutionItem(BaseModel):
    item: WorkItem
    updated_at: AwareDatetime
    location: str
    eligible: bool
