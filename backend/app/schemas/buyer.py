from datetime import date
from decimal import Decimal
from typing import Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.schemas.completed_tasks import (
    Action, Alert, FreshnessTimeline, HistoryEvent, LocationAndVendor, Money, Product,
)
from app.schemas.leadership import Severity

Status = Literal["Pending", "Assigned", "In Progress"]
Deadline = Literal["overdue", "today"]


class Scope(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    categories: list[str] = Field(default_factory=list)
    vendors: list[str] = Field(default_factory=list)
    rscs: list[str] = Field(default_factory=list)


class WorklistFilters(Scope):
    task_id: str | None = Field(None, min_length=1, max_length=50)
    alerts: list[Alert] = Field(default_factory=list)
    actions: list[Action] = Field(default_factory=list)
    statuses: list[Status] = Field(default_factory=list)
    deadline: Deadline | Literal["both"] | None = None
    min_cost: Decimal | None = Field(None, ge=0)
    max_cost: Decimal | None = Field(None, ge=0)
    search: str | None = Field(None, min_length=1, max_length=500)
    page: int = Field(1, ge=1)
    page_size: int = Field(25, ge=1, le=100)

    @model_validator(mode="after")
    def check_cost(self) -> Self:
        if self.min_cost is not None and self.max_cost is not None and self.min_cost > self.max_cost:
            raise ValueError("Minimum cost exceeds maximum cost")
        return self


class Exposure(BaseModel):
    count: int = 0
    cost: Money = Decimal(0)


class Distribution(BaseModel):
    rsc: str
    risk: Money = Decimal(0)
    overdue: Exposure = Field(default_factory=Exposure)
    today: Exposure = Field(default_factory=Exposure)


class Options(BaseModel):
    vendors: dict[str, str]
    rscs: list[str]


class BuyerInsights(Options):
    inventory: Money
    at_risk: Money
    distribution: list[Distribution]
    severity: list[Severity]


class WorkItem(BaseModel):
    task_id: str
    alert: Alert
    article_id: str
    article_name: str
    status: Status
    action: Action | None
    markdown_percentage: int | None
    cost: Money
    stop_sell: date
    freshness: int
    quantity: int
    due_date: date
    rsc: str
    vendor_id: str
    vendor_name: str
    po_id: str
    code_date: date


class Worklist(Options):
    records: list[WorkItem]
    total: int
    page: int
    page_size: int
    pending_ids: list[str]
    at_risk: Money
    critical: int
    pending: int
    projected: Money


class DateBounds(BaseModel):
    earliest: date
    suggested: date
    latest: date


class ReviewItem(BaseModel):
    updated_at: AwareDatetime
    officer_id: str | None
    revision_required: bool
    markdown_min: int
    markdown_max: int
    item: WorkItem
    officer: str | None
    recommended: Action | None
    available: dict[Action, DateBounds]


class OpenTask(ReviewItem):
    product: Product
    freshness_timeline: FreshnessTimeline
    location_and_vendor: LocationAndVendor
    action_history: list[HistoryEvent]


class ReviewRequest(BaseModel):
    task_ids: list[str] = Field(min_length=1)
    categories: list[str] = Field(default_factory=list)


class TaskReview(BaseModel):
    items: list[ReviewItem]
    total: Money


class ReasoningRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str = Field(min_length=1, max_length=50)
    updated_at: AwareDatetime


class BuyerReasoning(BaseModel):
    recommended: Action
    explanation: str
    status: Literal["generated", "unavailable", "timeout"]
    receipt: str | None = None


class BuyerFeedback(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    receipt: str = Field(min_length=1, max_length=4096)
    feedback: str = Field(min_length=1, max_length=500)


class TaskChange(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    task_id: str = Field(min_length=1, max_length=50)
    updated_at: AwareDatetime
    officer_id: str = Field(min_length=1, max_length=50)
    status: Status
    action: Action
    due_date: date
    comment: str | None = Field(None, max_length=500)
    markdown_percentage: int | None = Field(None, strict=True, ge=0, le=100)


class TaskChanges(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changes: list[TaskChange] = Field(min_length=1)

    @model_validator(mode="after")
    def check_batch(self) -> Self:
        if len({row.task_id for row in self.changes}) != len(self.changes):
            raise ValueError("Duplicate task")
        if len(self.changes) > 1 and any(row.status != "Pending" for row in self.changes):
            raise ValueError("Only Pending tasks can be submitted together")
        return self
