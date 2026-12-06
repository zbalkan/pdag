"""Immutable parse DAG and priority-ordered normalization search.

This module deliberately has no dependency on the rule loader or regex engine.
Matchers supply ordered candidates, not just a single local match.
"""
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from search_budget import SearchBudget


_MAX_FAILURE_CACHE_ENTRIES = 100_000


Scalar = str | int | float | bool | None
FieldPath = tuple[str, ...]
Assignment = tuple[FieldPath, Scalar]


@dataclass(frozen=True, slots=True)
class Candidate:
    end: int
    assignments: tuple[Assignment, ...] = ()


Matcher = Callable[[str, int], Iterable[Candidate]]


@runtime_checkable
class Continuation(Protocol):
    def visit(self, text: str, offset: int, budget: SearchBudget,
              continuation: Callable[[Candidate], bool]) -> bool: ...


@dataclass(frozen=True, slots=True)
class Edge:
    target: int
    priority: int
    order_key: tuple[str, ...]
    matcher: Matcher | Continuation


@dataclass(frozen=True, slots=True)
class Node:
    accepting: tuple[str, ...]
    edges: tuple[Edge, ...]


def materialize(assignments: tuple[Assignment, ...]) -> dict | None:
    """Commit a complete path; conflicting values or shapes reject the path."""
    result = {}
    for path, value in assignments:
        if not path or any(not part for part in path):
            raise ValueError(f"Invalid extraction path: {path!r}")
        current = result
        for part in path[:-1]:
            if part not in current:
                current[part] = {}
            elif not isinstance(current[part], dict):
                return None
            current = current[part]
        key = path[-1]
        if key in current:
            old = current[key]
            if type(old) is not type(value) or old != value:
                return None
        else:
            current[key] = value
    return result


@dataclass(frozen=True, slots=True)
class NormalizationGraph:
    nodes: tuple[Node, ...]
    # Only the qualified production trie builder supplies these node identities.
    failure_reusable: frozenset[int] = frozenset()

    def normalize(self, text: str) -> dict | None:
        """Return the record, preserving the existing record-only interface."""
        result = self.normalize_with_rule(text)
        return None if result is None else result[1]

    def normalize_with_rule(self, text: str, *, budget: SearchBudget | None = None
                            ) -> tuple[str, dict] | None:
        """Candidate-first DFS; exhaust children before accepting a terminal.

        Iterator transitions use an explicit stack. Native continuation edges
        reenter the same search while the native candidate is active, bounded
        by the shared invocation-local budget.
        """
        budget = SearchBudget() if budget is None else budget
        failed: set[tuple[int, int]] = set()
        # Saturation disables further insertions, not normalization. The
        # cache never grants additional matcher calls or candidate events.
        cache_limit = min(_MAX_FAILURE_CACHE_ENTRIES, max(0, budget.max_calls))
        budget.failure_cache_entries = budget.failure_cache_hits = 0

        def known_failure(node_id: int, offset: int) -> bool:
            if (node_id, offset) in failed:
                budget.failure_cache_hits += 1
                return True
            return False

        def alternatives(node_id: int, offset: int) -> Iterator[tuple[Edge, Candidate | None]]:
            for edge in self.nodes[node_id].edges:
                if isinstance(edge.matcher, Continuation):
                    yield edge, None
                else:
                    budget.consume_call()
                    for candidate in edge.matcher(text, offset):
                        budget.consume_event()
                        yield edge, candidate

        def checked(candidate: Candidate, offset: int) -> Candidate:
            if not offset <= candidate.end <= len(text):
                raise ValueError("Matcher returned an invalid input endpoint")
            return candidate

        def walk(node_id: int, offset: int, assignments: tuple[Assignment, ...]
                 ) -> tuple[str, dict] | None:
            if known_failure(node_id, offset):
                return None
            stack = [(node_id, offset, assignments, alternatives(node_id, offset))]
            while stack:
                node_id, offset, assignments, remaining = stack[-1]
                step = next(remaining, None)
                if step is not None:
                    edge, candidate = step
                    if candidate is None:
                        result = None

                        def resume(c: Candidate) -> bool:
                            nonlocal result
                            c = checked(c, offset)
                            result = walk(edge.target, c.end, assignments + c.assignments)
                            return result is not None

                        assert isinstance(edge.matcher, Continuation)
                        accepted = edge.matcher.visit(text, offset, budget, resume)
                        if accepted != (result is not None):
                            raise RuntimeError("Matcher returned inconsistent continuation result")
                        if accepted:
                            return result
                    else:
                        candidate = checked(candidate, offset)
                        if not known_failure(edge.target, candidate.end):
                            stack.append((edge.target, candidate.end,
                                          assignments + candidate.assignments,
                                          alternatives(edge.target, candidate.end)))
                    continue

                accepting = self.nodes[node_id].accepting
                if accepting and offset == len(text):
                    record = materialize(assignments)
                    if record is not None:
                        return accepting[0], record
                # Only normal exhaustion, including terminal rejection, is
                # memoized. Exceptions leave this block without insertion.
                if node_id in self.failure_reusable and len(failed) < cache_limit:
                    failed.add((node_id, offset))
                    budget.failure_cache_entries = len(failed)
                stack.pop()
            return None

        return walk(0, 0, ())


class GraphBuilder:
    """Mutable construction; finalization copies and validates all nodes."""

    def __init__(self):
        self._edges: list[list[Edge]] = [[]]
        self._accepting: dict[int, set[str]] = {}

    def add_node(self, rule: str | None = None) -> int:
        node = len(self._edges)
        self._edges.append([])
        if rule is not None:
            self.mark_accepting(node, rule)
        return node

    def _check_node(self, node: int) -> None:
        if not 0 <= node < len(self._edges):
            raise ValueError(f"Invalid graph node: {node}")

    def mark_accepting(self, node: int, rule: str) -> None:
        self._check_node(node)
        if not isinstance(rule, str) or not rule.strip():
            raise ValueError("An accepting rule identity is required")
        self._accepting.setdefault(node, set()).add(rule)

    def add_edge(self, source: int, edge: Edge) -> None:
        self._check_node(source)
        self._check_node(edge.target)
        if not edge.order_key:
            raise ValueError("A canonical transition order key is required")
        self._edges[source].append(edge)

    def freeze(self) -> NormalizationGraph:
        indegree = [0] * len(self._edges)
        for edges in self._edges:
            keys = [(edge.priority, edge.order_key) for edge in edges]
            if len(keys) != len(set(keys)):
                raise ValueError("Indistinguishable parallel transition precedence")
            for edge in edges:
                indegree[edge.target] += 1
        queue = deque(i for i, degree in enumerate(indegree) if degree == 0)
        visited = 0
        while queue:
            node = queue.popleft()
            visited += 1
            for edge in self._edges[node]:
                indegree[edge.target] -= 1
                if indegree[edge.target] == 0:
                    queue.append(edge.target)
        if visited != len(self._edges):
            raise ValueError("Parse graph contains a cycle")
        return NormalizationGraph(tuple(
            Node(tuple(sorted(self._accepting.get(i, ()))),
                 tuple(sorted(edges, key=lambda e: (-e.priority, e.order_key))))
            for i, edges in enumerate(self._edges)
        ))


def literal_matcher(literal: str) -> Matcher:
    def match(text: str, offset: int) -> Iterator[Candidate]:
        if text.startswith(literal, offset):
            yield Candidate(offset + len(literal))
    return match
