"""Resolve question entities locally before routing or querying a Leadership report."""

import re
from calendar import month_abbr, month_name
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from app.features.leadership_narrative import VOCABULARY
from app.schemas.leadership import AssistantFilters, AssistantIntent, AssistantQuestion

RSC = re.compile(r"\brsc\s*[-\u2010-\u2014]?\s*(\d+)\b", re.I)
MONTHS = {name.lower(): number for names in (month_name, month_abbr)
          for number, name in enumerate(names) if number}
MONTHS["sept"] = 9


class ScopeConflict(ValueError):
    """A clarification is required before selecting a report."""


def rsc_key(value: str) -> str:
    match = RSC.fullmatch(value.strip())
    return str(int(match[1])) if match else value.strip().casefold()


def _period(text: str, today: date) -> tuple[str, dict[str, int | None]]:
    changes: dict[str, int | None] = {}
    if re.search(r"\b(q[1-4]|quarters?|last \d+ months?|yesterday|weeks?)\b", text):
        raise ScopeConflict("Please specify a calendar month or year for this report.")

    def set_period(key: str, value: int | None) -> None:
        if key in changes and changes[key] != value:
            raise ScopeConflict("Please specify one reporting period at a time.")
        changes[key] = value

    def relative(match: re.Match[str]) -> str:
        previous = match[1] in ("last", "previous")
        if match[2] == "month":
            day = today.replace(day=1) - timedelta(days=1) if previous else today
            set_period("year", day.year)
            set_period("month", day.month)
        else:
            set_period("year", today.year - int(previous))
        return " "

    text = re.sub(r"\b(last|previous|this|current) (month|year)\b", relative, text)
    if re.search(r"\b(all months|full year|entire year)\b", text):
        set_period("month", None)
        text = re.sub(r"\b(all months|full year|entire year)\b", " ", text)
    calendar_period = re.compile(r"(?<![$\w])(?:19|20)\d{2}(?:-(\d{1,2}))?\b")
    for match in calendar_period.finditer(text):
        set_period("year", int(match[0][:4]))
        if match[1]:
            if not 1 <= int(match[1]) <= 12:
                raise ScopeConflict("Please use a month from January through December.")
            set_period("month", int(match[1]))
    text = calendar_period.sub(" ", text)
    for word in re.findall(r"\b[a-z]+\b", text):
        if word == "may" and re.search(r"\bmay (i|we|you)\b", text):
            continue
        if word in MONTHS:
            set_period("month", MONTHS[word])
            text = re.sub(rf"\b{word}\b", " ", text)
    return text, changes


@dataclass
class QuestionScope:
    filters: AssistantFilters
    text: str
    selected: dict[str, list[str]]
    labels: dict[tuple[str, str], str]
    period: dict[str, int | None]

    def label(self, intent: AssistantIntent) -> str:
        filters = self.filters
        month = filters.month if intent.topic != "trend" else None
        parts = [f"{month_name[month]} {filters.year}" if month else f"All months {filters.year}",
                 ", ".join(filters.regions) or "All regions", ", ".join(filters.rscs) or "All RSCs"]
        if intent.topic == "vendor":
            parts.append("All categories")
            parts.extend(self.labels.get(("vendors", key), key) for key in intent.ids)
        else:
            parts.append(", ".join(self.labels.get(("categories", key), key)
                                   for key in filters.categories) or "All categories")
        return " | ".join(parts)


def resolve_scope(
    request: AssistantQuestion, today: date, entities: list[tuple[str, str, str]],
) -> QuestionScope:
    text = re.sub(r"\S+@\S+", " ", request.question.casefold())
    text = " ".join(text.split())
    labels = {(kind, key): name for kind, key, name in entities}
    aliases: dict[str, set[tuple[str, str]]] = defaultdict(set)
    locations: dict[str, set[str]] = defaultdict(set)
    for (kind, key), name in labels.items():
        if kind == "rscs":
            locations[rsc_key(key)].add(key)
        else:
            aliases[name.casefold()].add((kind, key))
            if kind == "vendors" or (kind == "categories" and len(key) >= 3):
                aliases[key.casefold()].add((kind, key))

    selected: dict[str, list[str]] = {}
    text = re.sub(r"\brscs?\s+(\d+)\s*(?:and|vs\.?|versus|,)\s*(\d+)\b",
                  r"rsc \1 and rsc \2", text)
    for match in RSC.finditer(text):
        keys = locations[rsc_key(match[0])]
        if len(keys) != 1:
            raise ScopeConflict("I cannot identify a unique reporting RSC. Check the RSC number.")
        selected.setdefault("rscs", []).append(next(iter(keys)))
    text = RSC.sub(" ", text)

    # Prefer complete names over shorter names nested inside them.
    for alias in sorted(aliases, key=len, reverse=True):
        if alias not in text:
            continue
        pattern = rf"(?<!\w){re.escape(alias)}(?!\w)"
        if not re.search(pattern, text):
            continue
        if len(aliases[alias]) != 1:
            raise ScopeConflict("That name is ambiguous. Please specify the exact category or vendor ID.")
        kind, key = next(iter(aliases[alias]))
        selected.setdefault(kind, []).append(key)
        text = re.sub(pattern, " ", text)

    if re.search(r"\b(?:ven|v)\d+\b|\brsc\s*-\s*\w+", text):
        raise ScopeConflict("Check the requested identifier. It is not available for this report.")
    for kind in ("rscs", "regions", "categories", "vendors"):
        if re.search(rf"\ball {kind}\b", text):
            if kind in selected:
                raise ScopeConflict("Choose all or specific entries for the same filter.")
            selected[kind] = []
            text = re.sub(rf"\ball {kind}\b", " ", text)
        if kind in selected:
            selected[kind] = list(dict.fromkeys(selected[kind]))
            if len(selected[kind]) > 5:
                raise ScopeConflict("Please compare up to five entries at a time.")

    text, period = _period(text, today)
    if re.search(r"\b(?:category|region|vendor)\s*[:=]\s*\w+", text):
        raise ScopeConflict("I could not match that name. Please use a reporting name or identifier.")
    # Name removal leaves a gap. Check unresolved words immediately after an entity cue.
    cues = "for|in|region|category|vendor"
    if selected and re.search(r"\b(compare|vs|versus)\b", text):
        cues += "|compare|versus|vs|and"
    connectors = {"the", "a", "this", "my", "our", "all", "for", "in", "across", "return",
                  "returns", "rscs", "categories", "vendors", "regions", "actions", "scores",
                  "totals", "cost", "dollars", "percentages", "ranking", "rankings", "comparison"}
    for word in re.findall(rf"\b(?:{cues}) ([a-z]+)(?=[?.! ]*$| (?:and|vs|versus)\b)", text):
        if word not in VOCABULARY and word not in connectors:
            raise ScopeConflict("Please clarify the requested reporting name or identifier.")
    previous = request.history[-1] if request.history else None
    follow_up = re.search(r"^and\b|\b(what about|how about|those|them|that|same|instead|there)\b", text)
    base = request.filters
    if previous and previous.scope and previous.dashboard == request.filters and follow_up:
        base = previous.scope
    changes = {kind: keys for kind, keys in selected.items() if kind != "vendors"}
    filters = base.model_copy(update={**changes, **period})
    return QuestionScope(filters, " ".join(text.split()), selected, labels, period)
