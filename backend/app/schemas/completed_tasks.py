from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator


def round_cad(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


Money = Annotated[Decimal, AfterValidator(round_cad)]
Action = Literal["Vendor Return", "Markdown", "Donate", "Dump"]
Alert = Literal["High", "Medium"]


class TaskFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    categories: list[str] = Field(default_factory=list)
    from_date: date | None = None
    to_date: date | None = None
    rscs: list[Annotated[str, Field(min_length=1, max_length=50)]] = Field(default_factory=list)
    alert_types: list[Alert] = Field(default_factory=list)
    action_types: list[Action] = Field(default_factory=list)
    article_search: str | None = Field(None, min_length=1, max_length=500)
    sort_by: Literal["completed_at", "value_recovered"] = "completed_at"
    sort_order: Literal["asc", "desc"] = "desc"
    page: int = Field(1, ge=1, le=2147483647)
    page_size: int = Field(25, ge=1, le=100)

    @model_validator(mode="after")
    def check_dates(self) -> Self:
        if self.from_date and self.to_date and self.from_date > self.to_date:
            raise ValueError("from_date must be on or before to_date")
        return self


class CompletedTask(BaseModel):
    task_id: str
    alert_type: Alert
    action_type: Action
    markdown_percentage: int | None
    article_id: str
    article_name: str
    rsc: str
    completed_date: date
    value_recovered: Money | None


class TaskPage(BaseModel):
    default_from_date: date
    default_to_date: date
    rsc_options: list[str]
    records: list[CompletedTask]
    total: int
    page: int
    page_size: int


class Header(BaseModel):
    alert_type: Alert
    status: Literal["Completed"]
    due_date: date
    completed_at: datetime


class Product(BaseModel):
    task_id: str
    article_id: str
    article_description: str
    quantity: int


class FreshnessTimeline(BaseModel):
    po_scheduled_date: date
    date_received: date
    stop_sell_date: date
    code_date: date


class LocationAndVendor(BaseModel):
    po_id: str
    vendor_name: str
    rsc: str
    storage_location: str


class FinancialOutcome(BaseModel):
    cost_at_risk: Money
    action_type: Action
    markdown_percentage: int | None
    value_recovered: Money | None
    shrink: Money | None


class HistoryEvent(BaseModel):
    updated_at: datetime
    status: str
    user_name: str | None
    role_name: str | None
    attribution: Literal["missing", "invalid", "recorded"]
    comment: str | None
    due_date: date
    action_type: Action | None
    markdown_percentage: int | None
    changed_fields: list[str]


class TaskDetails(BaseModel):
    header: Header
    product: Product
    freshness_timeline: FreshnessTimeline
    location_and_vendor: LocationAndVendor
    financial_outcome: FinancialOutcome
    action_history: list[HistoryEvent]
