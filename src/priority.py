"""Conservative full-match language relations and build-time precedence."""
from collections.abc import Mapping
from enum import Enum, auto
from functools import cache
import heapq
import re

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


_REFERENCE = re.compile(r"%\{([A-Za-z0-9_]+)\}")
_UNION = re.compile(r"\(\?:%\{[A-Za-z0-9_]+\}(?:\|%\{[A-Za-z0-9_]+\})+\)")


def _branch_is_isolated(source: str) -> bool:
    """Whitelist features whose meaning is unchanged by a noncapturing union.

    Reject cross-branch capture references, global directives, inline flags,
    control verbs, recursion, conditionals, callouts and unfamiliar escapes.
    Assertions inside an isolated branch observe the same complete subject.
    """
    i = 0
    in_class = False
    while i < len(source):
        char = source[i]
        if char == "\\":
            i += 1
            if i == len(source):
                return False
            escape = source[i]
            if escape.isalnum() and escape not in "dDwWsSbBhnrtfvHaAe":
                return False
        elif in_class:
            if char == "[":
                return False
            if char == "]":
                in_class = False
        elif char == "[":
            if source[i + 1:i + 2] == "]" or source[i + 1:i + 3] == "^]":
                return False
            in_class = True
        elif char == "(":
            if source.startswith("(*", i):
                return False
            if source.startswith("(?", i) and not any(
                source.startswith(prefix, i)
                for prefix in ("(?:", "(?=", "(?!", "(?<=", "(?<!", "(?>")
            ):
                return False
        i += 1
    return not in_class


def union_inclusions(expanded: Mapping[str, str],
                     raw: Mapping[str, str]) -> set[tuple[str, str]]:
    """Prove non-strict inclusion of direct Grok union constituents.

    This does not assert strictness. Expansion and branch isolation must both
    be verified. An equivalent but unproved constituent may still receive a
    policy preference over its union.
    """
    result = set()
    for name, source in raw.items():
        if not _UNION.fullmatch(source) or name not in expanded:
            continue
        members = _REFERENCE.findall(source)
        if any(member not in expanded for member in members):
            continue
        sources = [expanded[member] for member in members]
        if expanded[name] != "(?:" + "|".join(f"(?:{s})" for s in sources) + ")":
            continue
        if not all(_branch_is_isolated(s) for s in sources):
            continue
        result.update((member, name) for member in members if member != name)
    return result


class PriorityIndex:
    """Verified inclusion constraints precede deterministic policy preferences.

    Higher integer rank is attempted first. Equal-language classes share ranks.
    Overrides order currently unconstrained classes (higher first); they cannot
    reverse a proven inclusion. Unknown names and contradictory overrides on
    equivalent patterns fail validation. Names only break policy ties.
    """

    def bulk_build(self, patterns: Mapping[str, str],
                   overrides: Mapping[str, int] | None = None, *,
                   raw_patterns: Mapping[str, str] | None = None) -> dict[str, int]:
        overrides = dict(overrides or {})
        if overrides.keys() - patterns.keys():
            raise ValueError("Priority override refers to an unknown motif")
        if any(type(value) is not int for value in overrides.values()):
            raise ValueError("Priority overrides must be integers")

        names = sorted(patterns)
        automata = {name: compile_regular(patterns[name]) for name in names}

        @cache
        def proven_relation(left: str, right: str) -> Relation:
            return Relation[compare_regular(automata[left], automata[right])]

        def relation(left: str, right: str) -> Relation:
            if (patterns[left] == patterns[right] or
                    (_fallback(patterns[left]) and _fallback(patterns[right]))):
                return Relation.EQUIVALENT
            if automata[left] is None or automata[right] is None:
                return Relation.UNKNOWN
            return proven_relation(left, right)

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


        # Non-strict inclusion is a structural policy preference, not a
        # strict-language proof. Never introduce a cycle into the strict order.
        def reachable(source: str, destination: str) -> bool:
            pending = [source]
            visited = set()
            while pending:
                current = pending.pop()
                if current == destination:
                    return True
                if current not in visited:
                    visited.add(current)
                    pending.extend(successors[current])
            return False

        for child, union in sorted(union_inclusions(patterns, raw_patterns or {})):
            first, second = representatives[child], representatives[union]
            if first == second or second in successors[first]:
                continue
            if relation(child, union) is Relation.STRICT_SUPERSET:
                raise ValueError("Union inclusion contradicts the language proof")
            if reachable(second, first):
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
