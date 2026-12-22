from datetime import date
from decimal import Decimal

from sqlalchemy import ColumnElement, Numeric, case


def recovered_value(
    cost: ColumnElement[Decimal],
    action: ColumnElement[str],
    percentage: ColumnElement[int],
    completed: ColumnElement[date],
    stop_sell: ColumnElement[date],
    code_date: ColumnElement[date],
    return_allowed: ColumnElement[bool],
) -> ColumnElement[Decimal]:
    """Return unrounded CAD for SQL ordering. Unresolved historical inputs stay null."""
    return case(
        (action.in_(["Donate", "Dump"]), Decimal(0)),
        (completed > stop_sell, Decimal(0)),
        (completed >= code_date, None),
        ((action == "Vendor Return") & return_allowed, cost),
        (
            (action == "Markdown") & percentage.between(0, 100),
            cost - cost * percentage * Decimal("0.01"),
        ),
        else_=None,
    ).cast(Numeric(19, 4))
