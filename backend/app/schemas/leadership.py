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


class FilterOptions(BaseModel):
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


class RSCResult(Outcome):
    rsc_number: str
    as_of: date
    recovery_pct: Decimal


class RSCPerformance(Report):
    records: list[RSCResult]
