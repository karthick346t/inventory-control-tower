"""Build and verify Leadership prose without disclosing report values to the model."""

import re
from dataclasses import dataclass

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from app.repositories.search import one_typo

# The model can paraphrase a relationship, but cannot reverse its meaning.
RELATIONS = {
    "exceeds": ("exceeds", "is higher than", "is greater than", "outweighs"),
    "below": ("is below", "is lower than", "is less than"),
    "equals": ("equals", "matches", "is equal to"),
    "rose": ("rose from", "increased from", "climbed from", "went up from"),
    "fell": ("fell from", "decreased from", "declined from", "went down from"),
    "steady": ("remained at", "stayed at", "held steady at"),
    "represents": ("represents", "accounts for", "makes up"),
    "is": ("is", "stands at", "comes to"),
}

# Keep the user's phrasing and word order only for approved analytical language.
VOCABULARY = frozenset("""
explain describe compare summarise summarize view dashboard summary simple simply terms plain english
brief briefly concise executive detail detailed key takeaway insights meaning means mean what how does
this that it tell me us more about trend movements changes changed pattern risk recovery recovered
shrink loss action outcomes inventory critical attention focus should we do next recommend prioritise
recommendations performance why caused drivers biggest highest lowest category vendor rsc
where which are concentrated exposure rising falling month increased decreased change investigate
need explanation clarify clarification expand elaborate elaboration further deeper depth walk through unpack
break down details clearer simpler easier understand confusing simplify rephrase shorten shorter condense
concise nutshell gist essentials bottom line one sentence words jargon less previous last answer again
suppliers supplier distributors distribution centres sites locations warehouse products groups losses
salvaged saved write offs money value recouped retrieved danger exposed vulnerable trajectory direction
evolved progression periods patterns moving across time performing performance leading lagging
""".split())


def approved_words(question: str, *, correct_typos: bool = False) -> list[str]:
    """Only emit words from the approved vocabulary, including after spelling correction."""
    words: list[str] = []
    for token in re.findall(r"[\w@.+-]+", question.casefold()):
        word = token.strip(".")
        if word in VOCABULARY:
            words.append(word)
        elif correct_typos and word.isalpha() and len(word) >= 5:
            matches = [candidate for candidate in VOCABULARY if one_typo(word, candidate)]
            if len(matches) == 1:
                words.append(matches[0])
    return words


@dataclass(frozen=True)
class Observation:
    subject: str
    relation: str
    evidence: str

    def sentence(self, verb: str | None = None, prefix: str = "") -> str:
        subject = self.subject
        if prefix:
            subject = prefix + subject[0].lower() + subject[1:]
        return f"{subject} {verb or RELATIONS[self.relation][0]} {self.evidence}."


@dataclass(frozen=True)
class Narrative:
    facts: dict[str, Observation]
    review: str
    note: str = ""
    figures: str = ""
    heading: str = ""
    actions: str = ""

    def messages(self, question: str, style: str) -> list[BaseMessage]:
        wording = " ".join(approved_words(question))
        patterns = []
        for key, fact in self.facts.items():
            verbs = " / ".join(RELATIONS[fact.relation])
            patterns.append(f"[{key}] ({verbs}) [{key}_evidence].")
        return [
            SystemMessage(
                "Interpret the request and write a short English briefing for a director. "
                "Lead with the most relevant observation. Use plain verbs for simple requests. "
                "Write every fact once, each on its own line. Replace parentheses with ONE listed "
                "verb phrase. Keep each bracketed subject and evidence pair intact. "
                "Optionally start a line with 'In plain terms, ', 'Overall, ', 'Meanwhile, ' or "
                "'For comparison, '. End each sentence with a period. "
                "Finish with a separate practical suggestion using Review, Check, Examine or Compare "
                "followed by [focus], optionally followed by ' before deciding what to prioritise' "
                "or ' to guide the next review'. Alternatively, interpret what the user wants to "
                "investigate and write one diagnostic question instead of the suggestion. "
                "Use: Which (categories|RSCs|actions|months) (account for|show|have) "
                "(the largest share of|the most|the least|the biggest change in) "
                "(shrink|recovered value|inventory at risk|high-risk stock)? "
                "Use only relevant dimensions. No other words, numbers, causes or markup."
            ),
            HumanMessage(f"Request: {wording}\nStyle: {style}\n" + "\n".join(patterns)),
        ]

    def render(self, style: str, output: object = None) -> str:
        sentences = self._validated(output) if isinstance(output, str) else None
        generated = bool(sentences)
        if not sentences:
            sentences = []
            for fact in self.facts.values():
                verbs = RELATIONS[fact.relation]
                verb = verbs[-1] if style == "simple" and fact.relation in ("rose", "fell") else verbs[0]
                sentences.append(fact.sentence(verb))
            sentences.append(f"Review {self.review}.")
        if style == "brief":
            return " ".join(filter(None, [self.heading, sentences[0]]))
        if style == "recommend":
            sentences.insert(0, sentences.pop())
        parts = [self.heading, " ".join(sentences), self.note]
        if style not in ("simple", "recommend") and not (generated and style == "summary"):
            parts.append(self.figures)
            if output == "actions":
                # Older providers can still return the original summary breakdown token.
                parts.append(self.actions)
        return "\n".join(part for part in parts if part)

    def _validated(self, output: str) -> list[str] | None:
        # Validate entire sentences before inserting local data. Reject partial or extra claims.
        lines = output.strip().splitlines()
        if len(lines) != len(self.facts) + 1:
            return None
        remaining = self.facts.copy()
        sentences = []
        for line in lines[:-1]:
            match = re.fullmatch(
                r"(In plain terms, |Overall, |Meanwhile, |For comparison, )?"
                r"\[([a-z_]+)\] ([a-z ]+) \[\2_evidence\]\.", line.strip(),
            )
            if not match:
                return None
            prefix, key, verb = match.groups()
            fact = remaining.pop(key, None)
            if not fact or verb not in RELATIONS[fact.relation]:
                return None
            sentences.append(fact.sentence(verb, prefix or ""))
        advice = lines[-1].strip()
        if re.fullmatch(
            r"Which (categories|RSCs|actions|months) (account for|show|have) "
            r"(the largest share of|the most|the least|the biggest change in) "
            r"(shrink|recovered value|inventory at risk|high-risk stock)\?", advice,
        ):
            return [*sentences, f"Next question to investigate: {advice}"]
        if not re.fullmatch(
            r"(Review|Check|Examine|Compare) \[focus\]"
            r"( before deciding what to prioritise| to guide the next review)?\.", advice,
        ):
            return None
        return [*sentences, advice.replace("[focus]", self.review)]
