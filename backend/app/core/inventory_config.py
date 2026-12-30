from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal, Self
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

type Action = Literal["Vendor Return", "Markdown", "Donate", "Dump"]


class AlertThresholds(BaseModel):
    after_stop_sell: Literal["Medium"]
    low_through_pct: float = Field(ge=0, le=100)
    medium_through_pct: float = Field(ge=0, le=100)

    @model_validator(mode="after")
    def check_order(self) -> Self:
        if self.low_through_pct >= self.medium_through_pct:
            raise ValueError("low_through_pct must be below medium_through_pct")
        return self


class ActionWindow(BaseModel):
    start: Literal["code_date", "stop_sell_date", "po_date_received"]
    inclusive: bool
    allowed: list[Action] = Field(min_length=1)
    preference: list[Action] = Field(min_length=1)

    @model_validator(mode="after")
    def check_preference(self) -> Self:
        if not set(self.preference).issubset(self.allowed):
            raise ValueError(f"{self.start} preference contains a disallowed action")
        return self


class BuyerActionConfig(BaseModel):
    options: list[Action] = Field(min_length=1)
    requires_true_po_flag: dict[Action, Literal["vendor_return_allowed"]]
    windows: list[ActionWindow]

    @model_validator(mode="after")
    def check_windows(self) -> Self:
        starts = [window.start for window in self.windows]
        if starts != ["code_date", "stop_sell_date", "po_date_received"]:
            raise ValueError("Expected windows in code_date, stop_sell_date, po_date_received order")
        for window in self.windows:
            if not set(window.allowed).issubset(self.options):
                raise ValueError(f"{window.start} allowed actions must appear in options")
        if [window.inclusive for window in self.windows] != [True, False, True]:
            raise ValueError("The restricted window must start after stop-sell")
        return self


class DueDateRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    anchor: Literal["stop_sell_date", "code_date", "today"]
    suggestion_days: int = Field(strict=True)
    latest_days: int = Field(strict=True)

    @model_validator(mode="after")
    def check_offsets(self) -> Self:
        if self.suggestion_days > self.latest_days:
            raise ValueError("Suggestion cannot exceed the due date limit")
        if self.anchor == "today" and self.suggestion_days <= 0:
            raise ValueError("Relative suggestion must be after today")
        if self.anchor == "code_date" and self.latest_days >= 0:
            raise ValueError("Due date must precede code date")
        if self.anchor == "stop_sell_date" and self.latest_days > 0:
            raise ValueError("Due date cannot follow stop-sell")
        return self


class RevisionConfig(BaseModel):
    from_statuses: list[Literal["Assigned", "In Progress"]] = Field(min_length=1)
    only_when_date_window_invalidates_action: Literal[True]
    next_status: Literal["Assigned"]
    retain_officer: Literal[True]


class TaskConfig(BaseModel):
    exposure_days: int = Field(gt=0)
    markdown_min: int = Field(strict=True, ge=0)
    markdown_max: int = Field(strict=True, le=100)
    buyer_action_alerts: list[Literal["Medium", "High"]] = Field(min_length=1)
    due_dates: dict[Action, DueDateRule]
    action_revision: RevisionConfig

    @model_validator(mode="after")
    def check_markdown(self) -> Self:
        if self.markdown_min > self.markdown_max:
            raise ValueError("Invalid Markdown range")
        return self


class DeliveryConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on_time_score: Decimal = Field(gt=0, le=100)
    penalty_per_late_day: Decimal = Field(ge=0)
    minimum_score: Decimal = Field(ge=0)

    @model_validator(mode="after")
    def check_floor(self) -> Self:
        if self.minimum_score > self.on_time_score:
            raise ValueError("Minimum delivery score exceeds on-time score")
        return self


class ScoreWeights(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on_time: Decimal = Field(gt=0)
    vendor_return: Decimal = Field(gt=0)
    donate: Decimal = Field(gt=0)
    dump: Decimal = Field(gt=0)


class VendorConfig(BaseModel):
    weights: ScoreWeights


class RecoveryConfig(BaseModel):
    recognize_on: Literal["Completed"]
    compare_date: Literal["completion_date"]
    full_loss_after_stop_sell: list[Action]


class BusinessClock(BaseModel):
    local_timezone: str


class ReallocationConfig(BaseModel):
    temporary_only: Literal[True]
    editable_statuses: set[Literal["Approved", "Declined"]]
    edit_before: Literal["till_date"]
    inclusive: StrictBool


class ReportingDefaults(BaseModel):
    model_config = ConfigDict(extra="forbid")

    completed_task_days: int = Field(strict=True, gt=0)
    leadership_period: Literal["previous_month", "latest_available"]
    recovery_medium_pct: int = Field(strict=True, gt=0, lt=100)
    recovery_high_pct: int = Field(strict=True, gt=0, le=100)

    @model_validator(mode="after")
    def check_bands(self) -> Self:
        if self.recovery_medium_pct >= self.recovery_high_pct:
            raise ValueError("Medium recovery threshold must be below high")
        return self


class InventoryConfig(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    reporting_defaults: ReportingDefaults
    business_clock: BusinessClock
    reallocation: ReallocationConfig
    alert: AlertThresholds
    buyer_action: BuyerActionConfig
    recovery: RecoveryConfig
    task: TaskConfig
    delivery: DeliveryConfig
    vendor_performance: VendorConfig

    @model_validator(mode="after")
    def check_actions(self) -> Self:
        anchors = {
            "Vendor Return": "stop_sell_date", "Markdown": "stop_sell_date",
            "Donate": "code_date", "Dump": "today",
        }
        if {name: rule.anchor for name, rule in self.task.due_dates.items()} != anchors:
            raise ValueError("Each action requires its matching due date anchor")
        if set(self.buyer_action.options) != set(anchors):
            raise ValueError("Missing buyer action")
        if set(self.buyer_action.requires_true_po_flag) != {"Vendor Return"}:
            raise ValueError("Vendor Return requires PO approval")
        if set(self.recovery.full_loss_after_stop_sell) != {"Vendor Return", "Markdown"}:
            raise ValueError("Invalid late recovery actions")
        code, late, received = self.buyer_action.windows
        if set(received.allowed) != set(anchors):
            raise ValueError("Missing action in the receipt window")
        if set(code.allowed) != {"Dump"} or set(late.allowed) != {"Donate", "Dump"}:
            raise ValueError("Invalid actions after stop-sell or at code date")
        return self


def load_inventory_config(path: Path) -> InventoryConfig:
    """Reject invalid thresholds and action settings before serving requests."""
    try:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        raise ValueError(f"Invalid YAML in {path.name}") from None
    rules = InventoryConfig.model_validate(config)
    zone = ZoneInfo(rules.business_clock.local_timezone)
    if rules.reporting_defaults.completed_task_days > datetime.now(zone).date().toordinal():
        raise ValueError("Completed Tasks range exceeds available calendar dates")
    return rules


def validate_inventory_config(path: Path) -> ZoneInfo:
    """Preserve the timezone interface for existing callers."""
    return ZoneInfo(load_inventory_config(path).business_clock.local_timezone)


inventory_rules = load_inventory_config(Path(__file__).resolve().parents[2] / "config" / "inventory_rules.yaml")
