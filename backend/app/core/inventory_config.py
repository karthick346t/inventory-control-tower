from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

type Action = Literal["Vendor Return", "Markdown", "Donate", "Dump"]


class AlertThresholds(BaseModel):
    low_through_pct: float = Field(ge=0, le=100)
    medium_through_pct: float = Field(ge=0, le=100)

    @model_validator(mode="after")
    def check_order(self) -> Self:
        if self.low_through_pct >= self.medium_through_pct:
            raise ValueError("low_through_pct must be below medium_through_pct")
        return self


class ActionWindow(BaseModel):
    start: str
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


class RecoveryConfig(BaseModel):
    full_loss_after_stop_sell: list[Action]


class BusinessClock(BaseModel):
    local_timezone: str


class InventoryConfig(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    business_clock: BusinessClock
    alert: AlertThresholds
    buyer_action: BuyerActionConfig
    recovery: RecoveryConfig


def validate_inventory_config(path: Path) -> ZoneInfo:
    """Reject invalid thresholds and action settings before serving requests."""
    try:
        config = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError:
        raise ValueError(f"Invalid YAML in {path.name}") from None
    rules = InventoryConfig.model_validate(config)
    return ZoneInfo(rules.business_clock.local_timezone)
