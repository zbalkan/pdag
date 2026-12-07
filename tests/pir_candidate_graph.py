"""REG05: ordered graph continuations over immutable, resumable IR motifs.

Explicit motif paths and provisional local priorities only. No automatic
Grok decomposition, precedence inference, extraction policy or native
fallback. Reuse the qualified independent IR candidate evaluator.
"""
from dataclasses import dataclass

from pir_ir import Budget, candidates


@dataclass(frozen=True, slots=True)
class Edge:
    motif: object
    target: int


@dataclass(frozen=True, slots=True)
class Node:
    edges: tuple
    accepting: tuple


def compile_paths(paths):
    """Build a trie from explicit (priority, immutable Op) occurrences.

    Only share prefixes with identical descriptor identity and priority.
    Caller may intern descriptors. Equal priorities retain insertion order
    from canonical rule names; this is a pilot policy, not production rank.
    """
    if not paths:
        raise ValueError("No entrypoints")
    edges = [{}]
    terminals = [[]]
    for name, path in sorted(paths.items()):
        node = 0
        for priority, motif in path:
            key = (priority, id(motif))
            step = edges[node].get(key)
            if step is None:
                step = Edge(motif, len(edges))
                edges[node][key] = step
                edges.append({})
                terminals.append([])
            node = step.target
        terminals[node].append(name)
    return tuple(Node(tuple(edge for _, edge in sorted(outgoing.items(),
                      key=lambda pair: pair[0][0])), tuple(accepting))
                 for outgoing, accepting in zip(edges, terminals))


def steps(node, text, offset, budget):
    # Edge-major: exhaust the current edge only after exploring each
    # candidate's entire continuation. Never group by candidate endpoint.
    for edge in node.edges:
        budget.tick()
        for end, raw in candidates(edge.motif, text, offset, budget):
            yield edge.target, end, raw


def matches(nodes, text, start=0, *, full=True, budget=None):
    """Yield ordered (rule, end, raw captures) without committing to a prefix.

    One invocation-local work budget. All live cursors and captures belong
    to this invocation, not the shared graph or motif descriptors.
    """
    if not isinstance(text, bytes) or not text.isascii():
        raise ValueError("ASCII byte subject required")
    if not 0 <= start <= len(text):
        raise ValueError("Invalid offset")
    budget = Budget() if budget is None else budget
    stack = [(0, start, (), iter(steps(nodes[0], text, start, budget)))]
    while stack:
        node, offset, raw, remaining = stack[-1]
        step = next(remaining, None)
        if step is not None:
            target, end, inner = step
            stack.append((target, end, raw + inner,
                          iter(steps(nodes[target], text, end, budget))))
            continue
        if not full or offset == len(text):
            for name in nodes[node].accepting:
                budget.tick()
                yield name, offset, tuple(sorted(raw))
        stack.pop()


def fullmatch(nodes, text, budget=None):
    result = next(matches(nodes, text, budget=budget), None)
    return None if result is None else (result[0], result[2])
