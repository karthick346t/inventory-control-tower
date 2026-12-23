from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class VendorFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    vendor_search: str | None = Field(None, min_length=1, max_length=200)
    rscs: list[Annotated[str, Field(min_length=1, max_length=50)]] = Field(default_factory=list)
    sort_by: Literal[
        "vendor_id", "vendor_name", "total_po", "on_time_delivery_pct", "dump_pct",
        "donate_pct", "vendor_return_pct", "performance_score",
    ] = "performance_score"
    sort_order: Literal["asc", "desc"] = "desc"
    year: int | None = Field(None, ge=1, le=9999)
    month: int | None = Field(None, ge=1, le=12)
    page: int = Field(1, ge=1, le=2147483647)
    page_size: int = Field(25, ge=1, le=100)


class VendorSummary(BaseModel):
    vendor_id: str
    vendor_name: str
    total_po: int
    on_time_delivery_pct: float
    dump_pct: float
    donate_pct: float
    vendor_return_pct: float
    performance_score: float


class VendorPage(BaseModel):
    records: list[VendorSummary]
    rsc_options: list[str]
    year_options: list[int]
    year: int
    month: int
    page: int
    page_size: int
    total: int
