from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from itertools import count

from sqlalchemy.orm import Session

from app.models import TaskVersion
from app.repositories import generation
from app.rules.buyer import alert_type, recommendation
from app.rules.tasks import due_dates


@dataclass
class GenerationCounts:
    evaluated: int = 0
    created: int = 0
    refreshed: int = 0
    skipped: int = 0
    reasons: Counter[str] = field(default_factory=Counter)

    @property
    def errors(self) -> int:
        return self.reasons.total()


def generate_pending_tasks(session: Session, clock: Callable[[], datetime]) -> GenerationCounts:
    """Process received positive balances in one transaction using a fresh ICT session."""
    result = GenerationCounts()
    with session.begin():
        generation.lock_generation(session)
        now = clock()
        if now.utcoffset() is None:
            raise ValueError("Expected a timezone-aware business clock")
        today = now.date()
        lines = generation.inventory(session, today)
        routes = generation.routing(session, today)
        versions = generation.history(session)
        used = {row.task_id for row in versions}
        next_ids = (f"TSK-B{i:08d}" for i in count(1))
        histories = defaultdict(list)
        linked = {}
        for row in versions:
            key = row.po_id, row.article_id, row.rsc_number
            histories[key].append(row)
            linked[row.rsc_number_article_id__po_id] = key
        counts = Counter((po.po_id, po.article_id, po.rsc_number) for po, _ in lines)
        result.evaluated = len(lines)
        for po, category in lines:
            key = po.po_id, po.article_id, po.rsc_number
            prior = histories[key]
            line_id = po.rsc_number_article_id__po_id
            if linked.get(line_id, key) != key or any(row.rsc_number_article_id__po_id != line_id for row in prior):
                result.reasons["link_mismatch"] += 1
                continue
            if prior and (prior[0].updated_at > now or any(row.status != "Pending" for row in prior)):
                continue
            alert = alert_type(po, today)
            if not alert:
                result.reasons["invalid_dates"] += 1
                continue
            action, _ = recommendation(po, alert, today)
            if not action:
                continue
            buyers = routes[category, po.rsc_number, "buyer"]
            officers = routes[category, po.rsc_number, "officer"]
            if counts[key] != 1 or len({row.task_id for row in prior}) > 1:
                result.reasons["duplicate_line_or_task"] += 1
                continue
            if len(buyers) != 1:
                result.reasons["ambiguous_buyer" if buyers else "missing_buyer"] += 1
                continue
            if len(officers) != 1:
                result.reasons["ambiguous_officer" if officers else "missing_officer"] += 1
                continue
            if prior and prior[0].alert_type == alert:
                continue
            values = dict(
                buyer_user_id=next(iter(buyers)), officer_user_id=next(iter(officers)),
                qty=po.qty, inventory_cost=po.inventory_cost, alert_type=alert, action_type=action,
                action_details=None, due_date=due_dates(action, today, po.stop_sell_date, po.code_date).suggested,
            )
            if prior:
                latest = prior[0]
                if latest.updated_at == now:
                    result.reasons["timestamp_conflict"] += 1
                    continue
                task_id = latest.task_id
                result.refreshed += 1
            else:
                suffix = po.po_id[-7:]
                task_id = f"TSK-R{int(suffix):08d}" if suffix.isdigit() else None
                if not task_id or task_id in used:
                    task_id = next(candidate for candidate in next_ids if candidate not in used)
                used.add(task_id)
                result.created += 1
            session.add(TaskVersion(
                task_id=task_id, updated_at=now, status="Pending", executed_user_id=None,
                po_id=po.po_id, article_id=po.article_id, rsc_number=po.rsc_number,
                rsc_number_article_id__po_id=po.rsc_number_article_id__po_id, **values,
            ))
        result.skipped = result.evaluated - result.created - result.refreshed - result.errors
    return result
