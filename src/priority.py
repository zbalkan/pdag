"""Conservative full-match language relations and build-time precedence.

The supported proof fragment is deliberately small: ASCII literal alternatives
and a single positive ASCII character class or literal with repetition bounds.
Unsupported expressions remain unknown. All patterns must have been validated
with PCRE2, with common default (case-sensitive) compilation options.
"""
from dataclasses import dataclass
from enum import Enum, auto
import heapq
import re
from collections.abc import Mapping


class Relation(Enum):
    EQUIVALENT = auto()
    STRICT_SUBSET = auto()
    STRICT_SUPERSET = auto()
    OVERLAPPING = auto()
    DISJOINT = auto()
    UNKNOWN = auto()


@dataclass(frozen=True, slots=True)
class Repeat:
    chars: frozenset[str]
    minimum: int
    maximum: int | None

    def accepts(self, value: str) -> bool:
        return (len(value) >= self.minimum
                and (self.maximum is None or len(value) <= self.maximum)
                and all(char in self.chars for char in value))


Language = Repeat | frozenset[str]
_REPEAT = re.compile(
    r"(?P<atom>[A-Za-z0-9 _-]|\[[A-Za-z0-9_-]+\])"
    r"(?P<quant>\*|\+|\?|\{[0-9]{1,5}(?:,[0-9]{0,5})?\})?(?P<lazy>\?)?"
)


def _class_chars(atom: str) -> frozenset[str] | None:
    if not atom.startswith("["):
        return frozenset(atom)
    body = atom[1:-1]
    result = set()
    index = 0
    while index < len(body):
        if index + 2 < len(body) and body[index + 1] == "-":
            start, end = map(ord, (body[index], body[index + 2]))
            if start > end or body[index] == "-" or body[index + 2] == "-":
                return None
            result.update(map(chr, range(start, end + 1)))
            index += 3
        else:
            if body[index] == "-" and index not in (0, len(body) - 1):
                return None
            result.add(body[index])
            index += 1
    return frozenset(result)


def _language(source: str) -> Language | None:
    # Wrapping is safe only when the entire inner expression is recognized.
    if source.startswith("(?:") and source.endswith(")"):
        return _language(source[3:-1])
    if re.fullmatch(r"[A-Za-z0-9 _-]*(?:\|[A-Za-z0-9 _-]*)*", source):
        return frozenset(source.split("|"))
    match = _REPEAT.fullmatch(source)
    if not match:
        return None
    quant = match["quant"]
    if match["lazy"] and quant is None:
        return None
    chars = _class_chars(match["atom"])
    if not chars:
        return None
    if quant is None:
        lower, upper = 1, 1
    elif quant == "*":
        lower, upper = 0, None
    elif quant == "+":
        lower, upper = 1, None
    elif quant == "?":
        lower, upper = 0, 1
    else:
        parts = quant[1:-1].split(",")
        lower = int(parts[0])
        upper = lower if len(parts) == 1 else int(parts[1]) if parts[1] else None
    if lower > 65535 or (upper is not None and (upper < lower or upper > 65535)):
        return None
    return Repeat(chars, lower, upper)


def _subset(left: Language, right: Language) -> bool:
    if isinstance(left, frozenset):
        if isinstance(right, frozenset):
            return left <= right
        return all(right.accepts(word) for word in left)
    if isinstance(right, frozenset):
        if left.maximum is None or left.maximum > max(map(len, right), default=-1):
            return False
        # Count only up to the size of the finite language.
        limit = len(right)
        total = 0
        for length in range(left.minimum, left.maximum + 1):
            if len(left.chars) > 1 and length >= limit.bit_length():
                return False
            total += len(left.chars) ** length
            if total > limit:
                return False
        return total == sum(left.accepts(word) for word in right)
    return (left.minimum >= right.minimum
            and (right.maximum is None or
                 (left.maximum is not None and left.maximum <= right.maximum))
            and (left.maximum == 0 or left.chars <= right.chars))


def _overlap(left: Language, right: Language) -> bool:
    if isinstance(left, frozenset):
        if isinstance(right, frozenset):
            return bool(left & right)
        return any(right.accepts(word) for word in left)
    if isinstance(right, frozenset):
        return _overlap(right, left)
    minimum = max(left.minimum, right.minimum)
    if minimum == 0:
        return True
    return (bool(left.chars & right.chars)
            and (left.maximum is None or left.maximum >= minimum)
            and (right.maximum is None or right.maximum >= minimum))


def _relation(left: Language, right: Language) -> Relation:
    a, b = _subset(left, right), _subset(right, left)
    if a and b:
        return Relation.EQUIVALENT
    if a:
        return Relation.STRICT_SUBSET
    if b:
        return Relation.STRICT_SUPERSET
    return Relation.OVERLAPPING if _overlap(left, right) else Relation.DISJOINT


def compare(left: str, right: str) -> Relation:
    """Compare validated PCRE2 sources under default full-match semantics."""
    if left == right or (_fallback(left) and _fallback(right)):
        return Relation.EQUIVALENT
    a, b = _language(left), _language(right)
    return Relation.UNKNOWN if a is None or b is None else _relation(a, b)


def _fallback(source: str) -> bool:
    # Operational fallback preference, not a proof of language containment.
    while source.startswith("(?:") and source.endswith(")"):
        source = source[3:-1]
    return source in {".*", ".*?"}


class PriorityIndex:
    """Order known inclusion constraints before applying policy preferences.

    Higher integer rank is attempted first. Equal-language classes share ranks.
    Overrides order currently unconstrained classes (higher first); they cannot
    reverse a proven inclusion. Unknown names and contradictory overrides on
    equivalent patterns fail validation. Names only break policy ties.
    """

    def bulk_build(self, patterns: Mapping[str, str],
                   overrides: Mapping[str, int] | None = None) -> dict[str, int]:
        overrides = dict(overrides or {})
        if overrides.keys() - patterns.keys():
            raise ValueError("Priority override refers to an unknown motif")
        if any(type(value) is not int for value in overrides.values()):
            raise ValueError("Priority overrides must be integers")

        names = sorted(patterns)
        languages = {name: _language(patterns[name]) for name in names}
        representatives: dict[str, str] = {}
        members: dict[str, list[str]] = {}
        for name in names:
            for representative in members:
                a, b = languages[name], languages[representative]
                if (patterns[name] == patterns[representative] or
                        (_fallback(patterns[name]) and _fallback(patterns[representative])) or
                        (a is not None and b is not None and
                         _relation(a, b) is Relation.EQUIVALENT)):
                    representatives[name] = representative
                    members[representative].append(name)
                    break
            else:
                representatives[name] = name
                members[name] = [name]

        successors = {name: set() for name in members}
        indegree = dict.fromkeys(members, 0)
        classes = list(members)
        for i, left in enumerate(classes):
            for right in classes[i + 1:]:
                a, b = languages[left], languages[right]
                if a is None or b is None:
                    continue
                relation = _relation(a, b)
                if relation is Relation.STRICT_SUBSET:
                    first, second = left, right
                elif relation is Relation.STRICT_SUPERSET:
                    first, second = right, left
                else:
                    continue
                successors[first].add(second)
                indegree[second] += 1

        def key(name: str) -> tuple[int, bool, str]:
            values = {overrides[member] for member in members[name] if member in overrides}
            if len(values) > 1:
                raise ValueError(f"Conflicting overrides for equivalent motifs: {members[name]}")
            return (-next(iter(values), 0), _fallback(patterns[name]), name)

        keys = {name: key(name) for name in classes}
        queue = [keys[name] for name in classes if indegree[name] == 0]
        heapq.heapify(queue)
        ranks = {}
        while queue:
            _, _, name = heapq.heappop(queue)
            ranks[name] = len(classes) - len(ranks)
            for successor in successors[name]:
                indegree[successor] -= 1
                if indegree[successor] == 0:
                    heapq.heappush(queue, keys[successor])
        if len(ranks) != len(classes):
            raise ValueError("Inconsistent specificity constraints")
        return {name: ranks[representatives[name]] for name in names}
