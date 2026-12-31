import json
import re
from dataclasses import dataclass
from datetime import datetime
from itertools import permutations
from time import time
from uuid import uuid4

import jwt
from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.inventory_config import Action
from app.core.llm import AITimeout, AIUnavailable, invoke_llm
from app.core.security import signing_key
from app.features.access import AccessDenied, buyer_id
from app.features.buyer import TaskConflict
from app.models import Article, TaskVersion
from app.repositories import ai_feedback, buyer
from app.rules.buyer import recommendation, work_item
from app.rules.recovery import action_outcome
from app.rules.tasks import due_dates
from app.schemas.buyer import BuyerReasoning, ReasoningRequest, Scope, WorkItem


@dataclass(frozen=True)
class RecommendationFacts:
    buyer: str
    category: str
    action: Action
    reason: str
    timing: str
    recovery: str
    details: dict[str, str]


def _requested_topics(history: list[tuple[str, str]]) -> list[str]:
    # Keep newer requests first. Never use a value or an instruction from free text.
    patterns = {
        "stop_sell": r"\bstop\s*sell\b",
        "code_date": r"\bcode\s*dates?\b",
        "freshness": r"\b(freshness|days left|remaining days|days remaining)\b",
        "due_date": r"\b(due|deadline)\b",
        "recovery": r"\b(cost|money|financial|recover(?:y|ed|able)?|loss|lost|shrink|risk)\b",
        "quantity": r"\b(quantity|qty|stock|cases)\b",
        "alert": r"\b(alert|severity)\b",
        "brief": r"\b(short|shorter|brief|concise)\b",
    }
    topics: list[str] = []
    for _, comment in history:
        text = " ".join(re.findall(r"[a-z]+", comment.casefold()))
        matches = [topic for topic, pattern in patterns.items() if re.search(pattern, text)]
        if not {"stop_sell", "code_date", "freshness", "due_date"}.intersection(matches):
            if re.search(r"\b(dates?|days|timing)\b", text):
                matches.append("timing")
        topics.extend(topic for topic in matches if topic not in topics)
    return topics


def _financial_detail(item: WorkItem, action: Action) -> tuple[str, str]:
    cost = f"Cost at risk is CAD {item.cost:,.2f}."
    if not item.cost:
        return "There is no remaining cost to recover.", cost + " Recovery and loss are both zero."
    if action == "Markdown":
        summary = "The amount recovered depends on the discount you choose."
        return summary, f"{cost} {summary}"
    recovered, lost = action_outcome(TaskVersion(action_type=action), item.cost)
    summary = (
        "Timely completion can recover the full inventory cost."
        if recovered else "This action does not recover inventory cost."
    )
    return summary, f"{cost} Expected recovery is CAD {recovered:,.2f} and loss is CAD {lost:,.2f}."


def current_facts(session: Session, now: datetime, selection: ReasoningRequest) -> RecommendationFacts:
    user = buyer_id(session)
    row = next(buyer.inventory(session, user, now, Scope(), selection.task_id), None)
    if not row:
        raise AccessDenied
    po, article, vendor, task = row
    item = work_item(po, article, vendor, task, now.date())
    if not item or task.status != "Pending" or task.updated_at != selection.updated_at:
        raise TaskConflict("This task changed. Review the worklist again.")

    action, allowed = recommendation(po, item.alert, now.date())
    if not action or action not in allowed:
        raise TaskConflict("No recommendation is available.")
    category = session.get(Article, po.article_id).category_id
    if action == "Vendor Return":
        reason = "The vendor accepts returns and the return window is still open."
    elif action == "Markdown":
        reason = "A discount can help sell the remaining stock while the sales window is open."
        if "Vendor Return" not in allowed:
            reason = "Returns are unavailable, but the item can still be sold at a discount."
    elif action == "Donate":
        reason = "The stop-sell date has passed, but donation is still permitted before the code date."
    else:
        reason = "The code date has been reached and disposal is the only eligible action."

    if item.freshness > 0:
        timing = f"Stop-sell is in {item.freshness} day{'s' if item.freshness != 1 else ''}."
    elif item.freshness == 0:
        timing = "Today is the stop-sell date."
    else:
        timing = f"The code date is {item.code_date:%d %b %Y}."

    recovery, financial_detail = _financial_detail(item, action)
    dates = due_dates(action, now.date(), item.stop_sell, item.code_date)
    details = {
        "stop_sell": f"Stop-sell date: {item.stop_sell:%d %b %Y}.",
        "code_date": f"Code date: {item.code_date:%d %b %Y}.",
        "freshness": f"Remaining freshness: {item.freshness} {'day' if abs(item.freshness) == 1 else 'days'}.",
        "due_date": f"Suggested due date: {dates.suggested:%d %b %Y}.",
        "recovery": financial_detail,
        "quantity": f"Remaining quantity: {item.quantity}.",
        "alert": f"Alert level: {item.alert}.",
        "timing": timing,
    }
    return RecommendationFacts(user, category, action, reason, timing, recovery, details)


def _recheck(session: Session, now: datetime, selection: ReasoningRequest, facts: RecommendationFacts) -> None:
    # Access and task status can change while the provider is responding.
    session.info.pop("current_user", None)
    with session.begin():
        if current_facts(session, now, selection) != facts:
            raise TaskConflict("The recommendation changed. Review the worklist again.")


def _prepare(session: Session, now: datetime, selection: ReasoningRequest) -> tuple[RecommendationFacts, list[str]]:
    with session.begin():
        facts = current_facts(session, now, selection)
        history = ai_feedback.recent_feedback(
            session, facts.buyer, now, category_id=facts.category, action=facts.action,
        )
    return facts, _requested_topics(history)


def _render(facts: RecommendationFacts, topics: list[str], order: tuple[str, ...]) -> str:
    # A valid provider response may still omit a requested fact. Include it locally in both paths.
    requested = [facts.details[key] for key in topics if key in facts.details]
    sentences = {"reason": facts.reason, "timing": facts.timing, "recovery": facts.recovery}
    if requested:
        parts = [facts.reason, *requested]
        if "brief" not in topics and len(requested) == 1:
            if "timing" in order and not {"stop_sell", "code_date", "freshness", "timing"}.intersection(topics):
                parts.append(facts.timing)
            elif "recovery" in order and "recovery" not in topics:
                parts.append(facts.recovery)
    else:
        parts = [sentences[key] for key in order]
    return f"{facts.action}: " + " ".join(parts)


async def _compose(facts: RecommendationFacts, topics: list[str]) -> str:
    # Closed vocabulary keeps provider output grounded. Insert exact timing only locally.
    sentences = {"reason": facts.reason, "timing": "[TIMING]", "recovery": "[RECOVERY]"}
    messages = [
        SystemMessage(content=(
            "Compose a concise explanation of the fixed recommendation. Return only two or three "
            "sentences copied verbatim from the supplied sentences, separated by spaces. Include "
            "reason exactly once. Choose timing and/or recovery and order them to emphasize the "
            "preferred topics. Copy placeholders literally. Do not repeat or add text."
        )),
        HumanMessage(content=json.dumps({
            "recommendation": facts.action, "sentences": sentences, "preferred_topics": topics,
        })),
    ]
    reply = await invoke_llm(messages)
    if reply.tool_calls or not isinstance(reply.content, str):
        raise AIUnavailable("Invalid explanation.")
    text = " ".join(reply.content.split())
    for size in (2, 3):
        for order in permutations(sentences, size):
            if "reason" in order and text == " ".join(sentences[key] for key in order):
                return _render(facts, topics, order)
    raise AIUnavailable("Invalid explanation.")


async def explain(session: Session, now: datetime, selection: ReasoningRequest) -> BuyerReasoning:
    facts, topics = await run_in_threadpool(_prepare, session, now, selection)
    fallback = BuyerReasoning(
        recommended=facts.action, status="unavailable",
        explanation=_render(facts, topics, ("reason", "timing", "recovery")),
    )
    if not settings.ai_enabled:
        return fallback
    try:
        explanation = await _compose(facts, topics)
    except AIUnavailable as exc:
        explanation = None
        if isinstance(exc, AITimeout):
            fallback.status = "timeout"
    await run_in_threadpool(_recheck, session, datetime.now(now.tzinfo), selection, facts)
    if not explanation:
        return fallback
    receipt = jwt.encode({
        "aud": "ict-buyer-feedback", "iss": settings.jwt_issuer, "sub": facts.buyer,
        "jti": str(uuid4()), "exp": int(time()) + settings.access_minutes * 60,
        "selection": selection.model_dump(mode="json"), "action": facts.action,
        "category": facts.category, "explanation": explanation,
    }, signing_key(), algorithm="HS256")
    return BuyerReasoning(recommended=facts.action, status="generated", explanation=explanation, receipt=receipt)
