"""Conservative full-match language relations and build-time precedence."""
from collections.abc import Mapping
from enum import Enum, auto
from functools import cache
import heapq

from regular_relations import compare_regular, compile_regular


class Relation(Enum):
    EQUIVALENT = auto()
    STRICT_SUBSET = auto()
    STRICT_SUPERSET = auto()
    OVERLAPPING = auto()
    DISJOINT = auto()
    UNKNOWN = auto()


def _fallback(source: str) -> bool:
    # Operational fallback preference, not general language containment.
    while source.startswith("(?:") and source.endswith(")"):
        source = source[3:-1]
    return source in {".*", ".*?"}


def compare(left: str, right: str) -> Relation:
    """Compare validated PCRE2 str sources with default full-match semantics."""
    if left == right or (_fallback(left) and _fallback(right)):
        return Relation.EQUIVALENT
    return Relation[compare_regular(compile_regular(left), compile_regular(right))]


class PriorityIndex:
    """Verified inclusion constraints precede deterministic policy preferences.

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
        automata = {name: compile_regular(patterns[name]) for name in names}

        @cache
        def relation(left: str, right: str) -> Relation:
            if (patterns[left] == patterns[right] or
                    (_fallback(patterns[left]) and _fallback(patterns[right]))):
                return Relation.EQUIVALENT
            return Relation[compare_regular(automata[left], automata[right])]

        representatives: dict[str, str] = {}
        members: dict[str, list[str]] = {}
        for name in names:
            for representative in members:
                if relation(name, representative) is Relation.EQUIVALENT:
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
                result = relation(right, left)
                if result is Relation.STRICT_SUBSET:
                    first, second = right, left
                elif result is Relation.STRICT_SUPERSET:
                    first, second = left, right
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
