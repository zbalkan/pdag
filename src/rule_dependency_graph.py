"""
rule_dependency_graph.py
-------------------------------------------------------
Lightweight dependency graph for Grok/liblognorm rulebases.

This version enforces *acyclicity at insertion time*:
every edge is validated before being added. If a new edge
would create a cycle, it is rejected immediately.

Purpose:
- Used during type registry / rule loading.
- Prevents circular references early (like liblognorm's loader).
- Provides optional topological sort for load ordering.
"""

from __future__ import annotations


class RuleDependencyGraph:
    """A minimal acyclic directed graph with incremental validation."""

    def __init__(self):
        # adjacency list representation
        self.edges: dict[str, set[str]] = {}
        self.nodes: set[str] = set()

    # ------------------------------------------------------------------
    def add_edge(self, src: str, dst: str):
        """
        Add a dependency edge (src -> dst).

        Validates immediately:
        - Self-dependency is rejected.
        - Cycles are prevented via reachability check.
        """
        if src == dst:
            raise ValueError(f"Self dependency detected for rule '{src}'")

        if self._is_reachable(dst, src):
            raise ValueError(
                f"Cycle prevented: adding edge {src} -> {dst} would form a loop."
            )

        self.nodes.update([src, dst])
        self.edges.setdefault(src, set()).add(dst)

    # ------------------------------------------------------------------
    def _is_reachable(self, start: str, target: str) -> bool:
        """
        Check if 'target' is reachable from 'start' using DFS.
        This ensures adding an inverse edge won't create a cycle.
        """
        stack = [start]
        visited = set()

        while stack:
            node = stack.pop()
            if node == target:
                return True
            for nxt in self.edges.get(node, ()):
                if nxt not in visited:
                    visited.add(nxt)
                    stack.append(nxt)
        return False

    # ------------------------------------------------------------------
    def topological_sort(self) -> list[str]:
        """
        Return nodes in a valid topological order.
        Raises ValueError if somehow a cycle exists (shouldn't happen).
        """
        indegree = {n: 0 for n in self.nodes}
        for src, dsts in self.edges.items():
            for dst in dsts:
                indegree[dst] += 1

        queue = [n for n, d in indegree.items() if d == 0]
        result: list[str] = []

        while queue:
            n = queue.pop()
            result.append(n)
            for dst in self.edges.get(n, ()):
                indegree[dst] -= 1
                if indegree[dst] == 0:
                    queue.append(dst)

        if len(result) != len(self.nodes):
            raise ValueError("Cycle detected during sort (inconsistent state)")

        return result

    # ------------------------------------------------------------------
    def __contains__(self, node: str) -> bool:
        return node in self.nodes

    def __repr__(self):
        total_edges = sum(len(v) for v in self.edges.values())
        return f"RuleDependencyGraph(nodes={len(self.nodes)}, edges={total_edges})"

    def summary(self) -> str:
        """Debug helper: return a readable summary."""
        lines = []
        for src, dsts in self.edges.items():
            for dst in dsts:
                lines.append(f"{src} -> {dst}")
        return "\n".join(sorted(lines))
