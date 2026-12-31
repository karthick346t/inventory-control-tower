import re
from calendar import month_name, monthrange
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import ValidationError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.llm import AIUnavailable, invoke_llm
from app.features.access import require_screen
from app.features.leadership import insights
from app.features.leadership_narrative import Narrative, Observation, approved_words
from app.features.leadership_scope import QuestionScope, ScopeConflict, resolve_scope
from app.models import LeadershipSnapshot
from app.repositories.leadership import category_labels, latest_snapshots, ranked_vendors, reporting_entities
from app.rules.leadership import action_outcomes, inventory_totals, percentage, rank_rscs, summarize_year
from app.schemas.auth import Screen
from app.schemas.leadership import (
    ActionOutcome, AssistantAnswer, AssistantFilters, AssistantIntent, AssistantQuestion, InventoryTotals, MonthlyTrend,
    SemanticIntent,
)

UNSUPPORTED = (
    "I can summarise the selected view or compare RSCs, categories and vendors. "
    "Try asking about inventory risk, recovery, shrink or action outcomes."
)
EMPTY = "No matching snapshots in the current view."


def _style(text: str) -> str:
    if re.search(r"\b(simple|simply|plain|layman|simplify|simpler)\b", text):
        return "simple"
    if re.search(r"\b(recommend\w*|prioriti[sz]\w*|attention|focus|should|next steps?)\b", text):
        return "recommend"
    if re.search(r"\b(brief\w*|concise|short)\b", text):
        return "brief"
    if re.search(r"\b(explain|interpret|analys\w*|analyz\w*|mean\w*|why|caus\w*|drivers?|insights?)\b", text):
        return "explain"
    return "direct"


def _topic(text: str) -> str | None:
    if re.search(r"\b(trends?|monthly|over time|movements?|changes?|changed|month.to.month|fluctuat\w*|increas\w*|declin\w*|decreas\w*|rose|fell|dropped|rising|falling)\b", text):
        return "trend"
    if re.search(r"\b(actions?|outcomes?|markdown|dump|donate|vendor returns?)\b", text):
        return "actions"
    if re.search(r"\bvendors?\b", text):
        return "vendor"
    if re.search(r"\brscs?\b", text):
        return "rsc"
    if re.search(r"\bcategor(y|ies)\b", text):
        return "category"
    if re.search(r"\b(summar\w+|overview|dashboard|highlights|briefing|this view)\b", text):
        return "summary"
    risk = re.search(r"\b(risks?|inventory|critical|severity|stock)\b", text)
    financial = re.search(r"\b(recover\w*|shrink\w*|loss\w*|lost)\b", text)
    if risk and financial:
        return "summary"
    if risk:
        return "risk"
    if financial:
        return "financial"
    return None


def _intent(request: AssistantQuestion) -> AssistantIntent | Literal["unresolved"] | None:
    text = request.question.lower()
    if re.search(r"\b(sql|password|employees?|salary|prompt|ignore|delete|forecast|predict|weather)\b", text):
        return None
    rank = re.search(r"\b(top|bottom|best|worst)\b(?:\s+(\d+))?", text)
    if rank and rank[2] and not 1 <= int(rank[2]) <= 10:
        return None
    previous = request.history[-1] if request.history else None
    style = _style(text)
    topic = _topic(text)
    if previous and text.rstrip("?.! ") in ("why", "why is that", "why did that happen"):
        return previous.model_copy(update={"style": "explain"})
    if previous and previous.topic == "trend" and re.search(
        r"\b(why|caus\w*|what about|how about|that|this pattern|did it|and shrink)\b", text
    ) and topic in (None, "financial", "risk"):
        return previous.model_copy(update={"style": style if style != "direct" else "explain"})
    if topic == "trend":
        if re.search(r"\b(vendors?|actions?|markdown|donate|dump)\b", text):
            return None
        return AssistantIntent(
            topic="trend", style=style if style != "direct" else "explain",
        )
    follow_up = topic is None
    if previous and topic is None:
        if rank and re.fullmatch(r"(?:and |what about )?(?:top|bottom|best|worst)(?: \d+)?[?. ]*", text):
            if previous.topic in ("category", "vendor", "rsc"):
                return previous.model_copy(update={
                    "bottom": rank[1] in ("bottom", "worst"),
                    "limit": int(rank[2]) if rank[2] else previous.limit,
                })
        if re.fullmatch(r"(and |what about )?(them|those|percentages|compare them)[?. ]*", text):
            return previous
        if re.fullmatch(r"(tell me more|break (it|that) down|more details)[?. ]*", text):
            topic = {"summary": "risk", "financial": "actions", "risk": "category"}.get(previous.topic)
    if previous and topic is None and style in ("brief", "simple"):
        return previous.model_copy(update={"style": style})
    if not topic and style != "direct" and re.search(
        r"\b(it|that|this|those|them|results|attention|priorities|next|focus|recommend\w*)\b", text
    ):
        if previous:
            return previous.model_copy(update={"style": style})
        topic = "summary"
    if not topic:
        return "unresolved" if not rank else None
    if style == "direct" and topic == "summary":
        style = "summary"
    elif style == "direct" and topic == "actions" and not follow_up:
        style = "explain"
    if previous and re.search(r"\b(their|those|them|these|what about|how about)\b", text):
        if previous.topic in ("category", "rsc") and topic == "financial":
            return previous
    return AssistantIntent(
        topic=topic, style=style, bottom=bool(rank and rank[1] in ("bottom", "worst")),
        limit=int(rank[2]) if rank and rank[2] else 5,
    )


def _follow_up_fallback(words: list[str], previous: AssistantIntent | None) -> AssistantIntent | None:
    if not previous:
        return None
    terms = set(words)
    if terms.intersection({"shorten", "shorter", "condense", "brief", "gist", "nutshell"}):
        return previous.model_copy(update={"style": "brief"})
    if terms.intersection({"simplify", "simpler", "easier", "plain", "jargon", "rephrase"}):
        return previous.model_copy(update={"style": "simple"})
    if terms.intersection({"explanation", "elaborate", "expand", "clarify", "details", "unpack", "explain"}):
        return previous.model_copy(update={"style": "explain"})
    return None


async def _semantic_intent(request: AssistantQuestion) -> AssistantIntent | None:
    words = approved_words(request.question, correct_typos=True)
    previous = request.history[-1] if request.history else None
    filler = {"what", "how", "tell", "me", "it", "about", "this", "that", "us", "are",
              "which", "where", "do", "does", "need"}
    if not set(words).difference(filler):
        return None
    if not settings.ai_enabled:
        return _follow_up_fallback(words, previous)

    # Never serialize whole intents here. They may contain private RSC or vendor identifiers.
    context = ", ".join(f"{item.topic}/{item.style}" for item in request.history)
    try:
        response = await invoke_llm([
            SystemMessage(
                "Classify a sanitized inventory reporting question. Return only JSON with keys "
                "topic and style. Topics: summary, risk, financial, actions, rsc, category, vendor, "
                "trend, previous, unsupported. Styles: direct, summary, simple, explain, recommend, brief. "
                "For requests to elaborate, simplify or shorten the last answer use previous and "
                "the appropriate style. Never infer a previous topic without history. Use unsupported "
                "for unrelated questions or insufficient information. Do not answer the question."
            ),
            HumanMessage(f"Earlier topics/styles, oldest first: {context or 'none'}\nRequest: {' '.join(words)}"),
        ])
        classified = SemanticIntent.model_validate_json(response.content)
    except (AIUnavailable, ValidationError):
        return _follow_up_fallback(words, previous)
    if classified.topic == "unsupported":
        return None
    if classified.topic == "previous" and not previous:
        return None
    if previous and classified.topic in ("previous", previous.topic):
        return previous.model_copy(update={"style": classified.style})
    return AssistantIntent(topic=classified.topic, style=classified.style)


def _money(value: Decimal) -> str:
    return f"CAD {value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):,.2f}"


def _rate(value: Decimal | None) -> str:
    return f"{value:.1f}%" if value is not None else "unavailable"


def _financial(totals: InventoryTotals) -> str:
    total = totals.recovered + totals.lost
    recovery = _rate(percentage(totals.recovered, total))
    shrink = _rate(percentage(totals.lost, total))
    return (f"Value recovered: {_money(totals.recovered)} ({recovery})\n"
            f"Shrink: {_money(totals.lost)} ({shrink})")


def _comparison(
    metric: str, ranked: list[tuple[str, Decimal]], figures: list[str], intent: AssistantIntent,
) -> str | Narrative:
    first, last = ranked[0], ranked[-1]
    label = f"The {metric} for {first[0]}"
    if len(ranked) == 1:
        observation = Observation(label, "is", _rate(first[1]))
    else:
        observation = Observation(
            f"{label} ({_rate(first[1])})", _relation(first[1], last[1]),
            f"the rate for {last[0]} ({_rate(last[1])})",
        )
    evidence = "\n".join(figures)
    if intent.style == "direct":
        if len(ranked) == 1:
            return evidence
        return evidence + "\n" + observation.sentence()
    lowest = min(ranked, key=lambda pair: pair[1])
    note = "The ranking does not establish the cause of the result."
    if metric == "vendor score":
        note = figures[0] + " " + note
        evidence = "\n".join(figures[1:])
    return Narrative({"comparison": observation}, f"the underlying outcomes for {lowest[0]}", note, evidence)


def _vendors(session: Session, today: date, filters: AssistantFilters, intent: AssistantIntent) -> str | Narrative:
    if not filters.month:
        return "Select one month to compare vendor performance."
    vendors = ranked_vendors(
        session, today, filters, filters.month, intent.ids, intent.bottom, len(intent.ids) or intent.limit,
    )
    if not vendors:
        return EMPTY
    lines = ["Vendor scores across all categories. Vendor snapshots have no category breakdown."]
    for vendor in vendors:
        lines.append(f"{vendor.vendor_id} {vendor.vendor_name}: {vendor.performance_score:.1f}% score, "
                     f"{vendor.on_time_delivery_pct:.1f}% on time, {vendor.total_po} POs")
    if set(intent.ids) - {row.vendor_id for row in vendors}:
        lines.append("Some requested vendors have no data in this view.")
    scores = [(row.vendor_name, Decimal(str(row.performance_score))) for row in vendors]
    return _comparison("vendor score", scores, lines, intent)


def _categories(session: Session, rows: list[LeadershipSnapshot], intent: AssistantIntent) -> str | Narrative:
    groups = defaultdict(list)
    for row in rows:
        groups[row.category_id].append(row)
    labels = category_labels(session, set(groups))
    totals = [(labels.get(key, key), inventory_totals(groups[key])) for key in sorted(groups)]
    totals.sort(key=lambda pair: pair[1].at_risk, reverse=not intent.bottom)
    lines = ["Categories by cost at risk"]
    for name, values in totals[:intent.limit]:
        lines.append(f"{name}: {_money(values.at_risk)} at risk\n{_financial(values)}")
    figures = "\n".join(lines)
    if intent.style == "direct":
        return figures
    name, values = max(totals[:intent.limit], key=lambda item: item[1].at_risk)
    return Narrative(
        {"category_risk": Observation(f"Cost at risk for {name}", "is", _money(values.at_risk)),
         "recovery_vs_loss": _outcome(values)},
        f"which RSCs hold high-risk stock in {name}", "This comparison ranks categories by exposure.",
        figures,
    )


def _rscs(rows: list[LeadershipSnapshot], intent: AssistantIntent) -> str | Narrative:
    if intent.ids:
        rows = [row for row in rows if row.rsc_number.upper() in intent.ids]
    ranking = "bottom" if intent.bottom else "top"
    records = rank_rscs(rows, ranking, len(intent.ids) or intent.limit)
    if not records:
        return "No matching RSC has a non-zero recovery denominator in this view."
    lines = [
        f"{row.rsc_number}: {_rate(row.recovery_pct)} recovered ({_money(row.recovered)}), "
        f"{_rate(row.shrink_pct)} shrink ({_money(row.lost)})"
        for row in records
    ]
    if set(intent.ids) - {row.rsc_number.upper() for row in records}:
        lines.append("Some requested RSCs have no ranked data in this view.")
    rates = [(row.rsc_number, row.recovery_pct) for row in records]
    return _comparison("recovery rate", rates, lines, intent)


def _actions(actions: list[ActionOutcome]) -> str:
    lines = []
    for action in actions:
        lost = _money(action.lost) if action.lost is not None else "not separately reported"
        lines.append(f"{action.action}: {_money(action.recovered)} recovered, shrink {lost}")
    return "\n".join(lines)


def _relation(left: Decimal, right: Decimal) -> str:
    if left == right:
        return "equals"
    return "exceeds" if left > right else "below"


def _outcome(totals: InventoryTotals) -> Observation:
    return Observation(
        f"The value recovered ({_money(totals.recovered)})", _relation(totals.recovered, totals.lost),
        f"the value lost ({_money(totals.lost)})",
    )


def _inventory(
    totals: InventoryTotals, figures: str, topic: str, style: str, actions: str = "",
) -> Narrative:
    facts = {}
    if topic != "financial":
        facts["inventory_at_risk"] = Observation(
            "Inventory at medium or high risk", "represents",
            f"{_money(totals.at_risk)} of the {_money(totals.total_inventory)} inventory total",
        )
        if totals.at_risk:
            high_share = _rate(percentage(totals.critical_inventory, totals.at_risk))
            facts["critical"] = Observation(
                "The high-risk portion", "is",
                f"{_money(totals.critical_inventory)} ({high_share} of the amount at risk)",
            )
    if topic != "risk":
        facts["recovery_vs_loss"] = _outcome(totals)
    if topic == "financial" or not totals.at_risk:
        focus = ("the action breakdown to see where losses were recorded"
                 if totals.lost else "the next snapshot for changes in exposure")
    elif totals.critical_inventory:
        focus = "the categories with high-risk stock first, then check which RSCs hold it"
    else:
        focus = "the medium-risk stock before it becomes critical"
    note = "Amounts at risk are potential losses. Shrink is value already lost." if topic == "summary" else ""
    if style == "simple":
        note = "At risk means stock may lose value. Shrink means value has already been lost."
    if style == "explain":
        if topic != "financial":
            note += " Medium and high risk together form the amount at risk. Critical stock is already included."
        if topic != "risk":
            note += " Recovery and shrink percentages use recovered plus lost value, not total inventory."
        note = note.strip() + " The snapshot alone cannot establish a cause."
    return Narrative(facts, focus, note, figures, actions=actions)


def _action_analysis(actions: list[ActionOutcome]) -> Narrative:
    facts = {}
    focus = "the action breakdown for any changes in reported outcomes"
    for key, label in (("recovered", "recovery"), ("lost", "shrink")):
        amounts = {item.action: getattr(item, key) for item in actions if getattr(item, key) is not None}
        largest = max(amounts.values())
        if not largest:
            facts[key] = Observation(f"Reported {label} across these actions", "is", _money(largest))
            continue
        names = " and ".join(name for name, value in amounts.items() if value == largest)
        facts[key] = Observation(
            f"The largest separately reported {label}", "is", f"{_money(largest)} for {names}",
        )
        if key == "lost":
            focus = f"the {names} cases to see whether earlier intervention was possible"
    return Narrative(facts, focus, "Vendor Return loss is not separately reported. "
                     "The totals alone cannot establish which action was most effective.", _actions(actions))


def _movement(label: str, values: list[Decimal], points: list[MonthlyTrend]) -> Observation:
    first, last = values[0], values[-1]
    if min(values) == max(values):
        return Observation(label, "steady", _money(first))
    peak = max(values)
    trough = min(values)
    if first == last:
        return Observation(f"The range for {label.lower()}", "is",
                           f"{_money(trough)} to {_money(peak)}, ending back at {_money(first)}")
    relation = "rose" if last > first else "fell"
    evidence = f"{_money(first)} to {_money(last)}"
    if peak > max(first, last):
        month = month_name[points[values.index(peak)].month]
        evidence += f", peaking at {_money(peak)} in {month}"
    if trough < min(first, last):
        month = month_name[points[values.index(trough)].month]
        evidence += f", dipping to {_money(trough)} in {month}"
    return Observation(label, relation, evidence)


def _trend(points: list[MonthlyTrend], year: int) -> Narrative | str:
    if not points:
        return EMPTY
    first, last = points[0], points[-1]
    if len(points) == 1:
        return f"Only {month_name[first.month]} {year} has data. A trend needs at least two reporting months."
    facts = {
        "risk": _movement("Cost at risk", [point.at_risk for point in points], points),
        "recovery": _movement("Value recovered", [point.recovered for point in points], points),
        "shrink": _movement("Shrink", [point.lost for point in points], points),
    }
    peak = max(points, key=lambda point: point.lost)
    focus = (f"the action breakdown for {month_name[peak.month]}, when shrink was highest"
             if peak.lost > min(point.lost for point in points) else "the monthly breakdown by category")
    note = "The snapshots do not establish a cause."
    if last.at_risk > first.at_risk and last.recovered > first.recovered:
        note = "More value was recovered, but exposure also grew. " + note
    elif last.recovered < first.recovered and last.lost >= first.lost:
        note = "Lower recovery was not accompanied by lower shrink. " + note
    elif last.lost > first.lost and last.at_risk <= first.at_risk:
        note = "Shrink grew even though exposure did not increase. " + note
    if any(point.as_of.day < monthrange(year, point.month)[1] for point in points):
        note += " Some snapshots precede month-end, so reporting windows may differ."
    if last.month - first.month + 1 > len(points):
        note += " Missing months are excluded."
    return Narrative(facts, focus, note, heading=f"{month_name[first.month]} to {month_name[last.month]} {year}")


def _report(
    session: Session, today: date, filters: AssistantFilters, intent: AssistantIntent,
) -> str | Narrative:
    if intent.topic == "vendor":
        return _vendors(session, today, filters, intent)
    if intent.topic == "trend":
        if intent.ids:
            selected = [key for key in intent.ids if not filters.rscs or key in filters.rscs]
            if not selected:
                return EMPTY
            filters = filters.model_copy(update={"rscs": selected})
        return _trend(insights(session, filters, today).trend, filters.year)
    rows = list(session.scalars(latest_snapshots(today, filters)))
    if not rows:
        return EMPTY
    if intent.topic == "category":
        return _categories(session, rows, intent)
    if intent.topic == "rsc":
        return _rscs(rows, intent)
    if intent.topic == "actions":
        return _action_analysis(action_outcomes(rows))

    if intent.topic == "financial":
        totals = inventory_totals(rows)
        if intent.style == "direct":
            return _financial(totals)
        return _inventory(totals, _financial(totals), intent.topic, intent.style)

    report = summarize_year(rows, filters.year, filters.month)
    totals = report.totals
    if not totals:
        return EMPTY
    inventory = (f"Total inventory: {_money(totals.total_inventory)}\n"
                 f"Cost at risk: {_money(totals.at_risk)}\n"
                 f"Critical inventory: {_money(totals.critical_inventory)}")
    severity = "\n".join(
        f"{item.severity}: {_money(item.value)} ({_rate(item.percentage)})" for item in report.severity
    )
    if intent.topic == "risk" and intent.style == "direct":
        return f"{inventory}\n{severity}"
    if intent.topic == "risk":
        return _inventory(totals, severity, intent.topic, intent.style)
    figures = (f"Latest snapshot: {report.as_of}. Total inventory: {_money(totals.total_inventory)}. "
               f"Cost at risk: {_money(totals.at_risk)}. High: {_money(totals.critical_inventory)}.\n"
               f"{_financial(totals)}")
    return _inventory(totals, figures, intent.topic, intent.style, _actions(report.actions))


def _resolve(session: Session, today: date, request: AssistantQuestion) -> QuestionScope:
    with session.begin():
        require_screen(session, Screen.LEADERSHIP)
        return resolve_scope(request, today, reporting_entities(session, today))


def _route(request: AssistantQuestion, scope: QuestionScope) -> AssistantIntent | Literal["unresolved"] | None:
    selected = scope.selected
    text = scope.text
    previous = request.history[-1] if request.history else None
    scope_only = not re.sub(
        r"\b(what|how|and|about|for|in|during|instead|the|same|please|show|me|now|of|from|at)\b|[?.!, ]",
        "", text,
    )
    if scope_only and (selected or scope.period):
        if previous and "vendors" not in selected and re.search(r"\b(and|instead|about|same)\b", text):
            return previous
        if not set(selected).intersection({"rscs", "categories", "vendors"}):
            text = "summary " + text
    topic = _topic(text)
    compare = re.search(r"\b(compare|vs|versus|comparison)\b", text)
    if "vendors" in selected:
        if topic in ("trend", "actions"):
            return None
        text = "vendor " + text
    elif topic != "trend" and (compare or not topic):
        if len(selected.get("categories", [])) > 1:
            text = "categories " + text
        elif "rscs" in selected:
            text = "rsc " + text
        elif "categories" in selected:
            text = "category " + text
    return _intent(request.model_copy(update={"question": text}))


def _prepare(
    session: Session, today: date, scope: QuestionScope, intent: AssistantIntent,
) -> str | Narrative:
    with session.begin():
        require_screen(session, Screen.LEADERSHIP)
        return _report(session, today, scope.filters, intent)


async def answer(session: Session, today: date, request: AssistantQuestion) -> AssistantAnswer:
    try:
        scope = await run_in_threadpool(_resolve, session, today, request)
    except ScopeConflict as exc:
        return AssistantAnswer(answer=str(exc))
    intent = _route(request, scope)
    recognized = isinstance(intent, AssistantIntent)
    if not recognized:
        if intent != "unresolved":
            return AssistantAnswer(answer=UNSUPPORTED)
        intent = await _semantic_intent(request.model_copy(update={"question": scope.text}))
        if intent is None:
            return AssistantAnswer(answer=UNSUPPORTED)

    if intent.scope and intent.dashboard == request.filters and not scope.selected and not scope.period:
        scope.filters = intent.scope
    if intent.topic == "vendor" and "vendors" in scope.selected:
        intent = intent.model_copy(update={"ids": scope.selected["vendors"]})
    elif intent.topic in ("trend", "rsc") and "rscs" in scope.selected:
        intent = intent.model_copy(update={"ids": scope.selected["rscs"]})
    overridden = scope.filters != request.filters
    intent = intent.model_copy(update={
        "scope": scope.filters if overridden else None,
        "dashboard": request.filters if overridden else None,
    })

    report = await run_in_threadpool(_prepare, session, today, scope, intent)
    label = scope.label(intent)
    if isinstance(report, str):
        if report == EMPTY and scope.filters.regions and scope.filters.rscs:
            report += " Check whether the RSC and region overlap for this period."
        return AssistantAnswer(answer=report, intent=intent, scope_label=label)

    output = None
    if settings.ai_enabled and recognized and intent.style != "direct":
        try:
            response = await invoke_llm(report.messages(scope.text, intent.style))
            output = response.content
        except AIUnavailable:
            output = None
    return AssistantAnswer(answer=report.render(intent.style, output), intent=intent, scope_label=label)
