from sqlalchemy import ColumnElement, Select, case
from sqlalchemy.orm import Session


def one_typo(query: str, candidate: str) -> bool:
    """Accept one insertion, deletion, substitution or adjacent transposition."""
    if abs(len(query) - len(candidate)) > 1:
        return False
    if len(query) > len(candidate):
        query, candidate = candidate, query
    index = next((i for i, char in enumerate(query) if char != candidate[i]), len(query))
    if len(query) < len(candidate):
        return query[index:] == candidate[index + 1:]
    if query[index + 1:] == candidate[index + 1:]:
        return True
    return (
        query[index:index + 2] == candidate[index:index + 2][::-1]
        and query[index + 2:] == candidate[index + 2:]
    )


def match_rank(query: str, identifier: str, name: str) -> int | None:
    query = query.strip().casefold()
    identifier, name = identifier.casefold(), name.casefold()
    if query in (identifier, name):
        return 0
    if query in identifier or query in name:
        return 1
    if len(query) < 4 or not any(char.isalnum() for char in query):
        return None
    words = name.split()
    width = len(query.split())
    phrases = (" ".join(words[i:i + width]) for i in range(len(words) - width + 1))
    digits = sorted(char for char in query if char.isdigit())
    hyphenated_parts = (part for word in words if "-" in word for part in word.split("-") if part)
    for candidate in (identifier, *phrases, *hyphenated_parts):
        # Allow transposed digits without matching every nearby product number.
        if abs(len(query) - len(candidate)) > 1:
            continue
        if sorted(char for char in candidate if char.isdigit()) != digits:
            continue
        if one_typo(query, candidate):
            return 2
    return None


def search_priority(
    session: Session, candidates: Select, query: str, identifier: ColumnElement,
    *, partial_names: bool = False,
) -> ColumnElement:
    """Rank distinct IDs from the already scoped and filtered query."""
    matches: dict[int, list[str]] = {0: [], 1: [], 2: []}
    term = query.strip().casefold()
    for key, name in session.execute(candidates.distinct()):
        rank = match_rank(query, key, name)
        if rank is None and partial_names and len(term) >= 4 and term.isalpha():
            # A short vendor search can contain a typo inside a longer word.
            folded = name.casefold()
            if any(
                one_typo(term, folded[start:start + size])
                for start in range(len(folded) - len(term) + 2)
                for size in (len(term), len(term) + 1, len(term) - 1)
            ):
                rank = 2
        if rank is not None:
            matches[rank].append(key)
    return case(*[(identifier.in_(keys), rank) for rank, keys in matches.items()], else_=None)
