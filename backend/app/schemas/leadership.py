from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

ScopeKey = Annotated[str, Field(min_length=1, max_length=100)]


class LeadershipFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    year: int | None = Field(None, ge=1, le=9999)
    month: int | None = Field(None, ge=1, le=12)
    categories: list[ScopeKey] = Field(default_factory=list)
    regions: list[ScopeKey] = Field(default_factory=list)
    rscs: list[ScopeKey] = Field(default_factory=list)


class AssistantFilters(LeadershipFilters):
    year: int = Field(ge=1, le=9999)
    categories: list[ScopeKey] = Field(default_factory=list, max_length=100)
    regions: list[ScopeKey] = Field(default_factory=list, max_length=100)
    rscs: list[ScopeKey] = Field(default_factory=list, max_length=100)


AssistantTopic = Literal["summary", "risk", "financial", "actions", "rsc", "category", "vendor", "trend"]
AssistantStyle = Literal["direct", "summary", "simple", "explain", "recommend", "brief"]


class SemanticIntent(BaseModel):
    """Only the server can supply identifiers, ranking and reporting filters."""

    model_config = ConfigDict(extra="forbid")

    topic: AssistantTopic | Literal["previous", "unsupported"]
    style: AssistantStyle


class AssistantIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: AssistantTopic
    dashboard: AssistantFilters | None = Field(None, exclude_if=lambda value: value is None)
    scope: AssistantFilters | None = Field(None, exclude_if=lambda value: value is None)
    style: AssistantStyle = "direct"
    bottom: bool = False
    ids: list[ScopeKey] = Field(default_factory=list, max_length=5)
    limit: int = Field(5, ge=1, le=10)


class AssistantQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=500)
    filters: AssistantFilters
    history: list[AssistantIntent] = Field(default_factory=list, max_length=4)


class AssistantAnswer(BaseModel):
    answer: str
    scope_label: str | None = None
    intent: AssistantIntent | None = None


class FilterOptions(BaseModel):
    default_year: int | None = None
    default_month: int | None = None
    periods: dict[int, list[int]]
    categories: dict[str, str]
    regions: dict[str, list[str]]
    rscs: list[str]


class RankingFilters(LeadershipFilters):
    ranking: Literal["top", "bottom"] = "top"
    count: int = Field(10, ge=1)


class Report(BaseModel):
    source: Literal["fact_leadership"] = "fact_leadership"
    currency: Literal["CAD"] = "CAD"
    year: int
    month: int | None
    as_of: date | None


class Severity(BaseModel):
    severity: Literal["Low", "Medium", "High"]
    value: Decimal
    percentage: Decimal | None


class ActionOutcome(BaseModel):
    action: str
    recovered: Decimal
    lost: Decimal | None


class Outcome(BaseModel):
    recovered: Decimal
    lost: Decimal


class InventoryTotals(Outcome):
    total_inventory: Decimal
    critical_inventory: Decimal
    at_risk: Decimal


class MonthlyTrend(Outcome):
    month: int
    as_of: date
    at_risk: Decimal


class Insights(Report):
    totals: InventoryTotals | None
    severity: list[Severity]
    actions: list[ActionOutcome]
    trend: list[MonthlyTrend]


class CurrentAllocation(BaseModel):
    buyer: str | None
    officer_role: str | None
    officer: str | None


class RSCResult(Outcome):
    allocation: CurrentAllocation | None = None
    rsc_number: str
    as_of: date
    recovery_pct: Decimal
    shrink_pct: Decimal
    shrink_band: Literal["low", "medium", "high"]
    recovery_band: Literal["low", "medium", "high"]


class RSCPerformance(Report):
    recovery_medium_pct: int
    recovery_high_pct: int
    shrink_low_max_pct: int
    shrink_medium_max_pct: int
    records: list[RSCResult]
