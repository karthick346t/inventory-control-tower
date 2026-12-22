from sqlalchemy import Label, SQLColumnExpression, func


def snapshot_rank(report_date: SQLColumnExpression, *keys: SQLColumnExpression) -> Label:
    """Rank cumulative snapshots within each filtered reporting group."""
    return func.row_number().over(
        partition_by=keys, order_by=report_date.desc(),
    ).label("snapshot_rank")
