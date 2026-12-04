"""Immutable parse DAG and priority-ordered normalization search.

This module deliberately has no dependency on the rule loader or regex engine.
Matchers supply ordered candidates, not just a single local match.
"""
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass


Scalar = str | int | float | bool | None
FieldPath = tuple[str, ...]
Assignment = tuple[FieldPath, Scalar]


@dataclass(frozen=True, slots=True)
class Candidate:
    end: int
    assignments: tuple[Assignment, ...] = ()


Matcher = Callable[[str, int], Iterable[Candidate]]


@dataclass(frozen=True, slots=True)
class Edge:
    target: int
    priority: int
    order_key: tuple[str, ...]
    matcher: Matcher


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

    def normalize(self, text: str) -> dict | None:
        """Return the record, preserving the existing record-only interface."""
        result = self.normalize_with_rule(text)
        return None if result is None else result[1]

    def normalize_with_rule(self, text: str) -> tuple[str, dict] | None:
        """Explore ordered candidates before accepting the current terminal.

        Retain each frame's extraction state and lazy candidate iterator.
        Canonical rule-name order resolves identical-path terminal ties.
        """
        def alternatives(node_id: int, offset: int) -> Iterator[tuple[int, Candidate]]:
            for edge in self.nodes[node_id].edges:
                for candidate in edge.matcher(text, offset):
                    if not offset <= candidate.end <= len(text):
                        raise ValueError("Matcher returned an invalid input endpoint")
                    yield edge.target, candidate

        stack: list[tuple[int, int, tuple[Assignment, ...],
                          Iterator[tuple[int, Candidate]]]] = [(0, 0, (), alternatives(0, 0))]
        while stack:
            node_id, offset, assignments, remaining = stack[-1]
            step = next(remaining, None)
            if step is not None:
                target, candidate = step
                stack.append((target, candidate.end,
                              assignments + candidate.assignments,
                              alternatives(target, candidate.end)))
                continue

            # Exhaust children first, then consider this frame's terminal.
            accepting = self.nodes[node_id].accepting
            if accepting and offset == len(text):
                record = materialize(assignments)
                if record is not None:
                    return accepting[0], record
            stack.pop()
        return None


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
