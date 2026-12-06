"""Independent, test-only precedence oracle over separate rule traces.

Use qualified decomposition and registry ranks as inputs, not production
nodes, edges, traversal, matchers or failure reuse. Each rule's first valid
trace is ordered lexicographically by (local edge policy, native candidate
ordinal). A terminal sentinel follows every outgoing edge. The least trace
is therefore the first successful candidate-first DFS path; identical
traces use canonical rule identity. Resource equivalence is not asserted.
"""
from itertools import combinations
import re

import pcre2

from grok_rule_compiler import GrokRuleCompiler
from motif_graph_builder import decompose
from reference_normalizer import CompleteRule
from priority import union_inclusions
from regular_relations import compile_regular, compare_regular


def _merge(left, right):
    """Independently combine extracted records; conflicts cannot be undone."""
    result = left.copy()
    for key, value in right.items():
        if key not in result:
            result[key] = value
        elif isinstance(result[key], dict) and isinstance(value, dict):
            nested = _merge(result[key], value)
            if nested is None:
                return None
            result[key] = nested
        elif type(result[key]) is not type(value) or result[key] != value:
            return None
    return result


def make_rule_trace(base, complex_, registry, name):
    """Return a single-rule trace function; native patterns are per position."""
    definitions = base | complex_
    synthetic = "REFERENCE_TRACE_FRAGMENT"
    while synthetic in definitions:
        synthetic += "_"
    compiled = registry.entries[name].compiled
    parts = decompose(definitions[name], compiled.source)
    generated = {m.raw_source: m for m in registry.entries.values()
                 if m.role == "composite"}
    callbacks = {}
    steps = []
    for i, part in enumerate(parts):
        if part.kind == "literal":
            steps.append(((0, 0, "literal", part.source, 0), part.source, None, None))
            continue
        if part.kind == "motif":
            rank = registry.entries[part.motif].rank
            fragment = GrokRuleCompiler(base, complex_ | {synthetic: part.source})
            rule = fragment.compile_rule(synthetic, jit=False)
        else:
            entry = generated[part.source]
            rank, rule = entry.rank, entry.compiled
        terminal = part.kind == "composite" and part.terminal
        key = (1, -rank, part.kind, part.source, int(not part.terminal))
        reference = CompleteRule(rule.source, rule.captures, jit=False)
        matcher = pcre2.compile(
            "(?:" + rule.source + ")" + (r"\z" if terminal else "") + r"(?C1)",
            flags=pcre2.NOOPT, jit=False, callout=lambda block, i=i: callbacks[i](block),
        )
        steps.append((key, None, matcher, reference))

    def first(subject):
        def walk(i, offset, record):
            if i == len(steps):
                # Any outgoing edge precedes terminal acceptance at a shared
                # node, including a zero-width child at the same offset.
                return ((((2, 0, "", "", 0), 0),), record) if offset == len(subject) else None
            key, literal, matcher, reference = steps[i]
            if literal is not None:
                if not subject.startswith(literal, offset):
                    return None
                tail = walk(i + 1, offset + len(literal), record)
                return None if tail is None else (((key, 1),) + tail[0], tail[1])

            ordinal = 0
            result = error = None

            def candidate(block):
                nonlocal ordinal, result, error
                ordinal += 1
                try:
                    fragment = reference.extract(block)
                    merged = None if fragment is None else _merge(record, fragment)
                    if merged is not None:
                        start, end = block.span()
                        if start != offset or not offset <= end <= len(subject):
                            raise AssertionError("Invalid reference candidate span")
                        tail = walk(i + 1, end, merged)
                        if tail is not None:
                            result = (((key, ordinal),) + tail[0], tail[1])
                            return pcre2.CalloutReturn.PASS
                    return pcre2.CalloutReturn.FAIL
                except BaseException as exc:
                    error = exc
                    return pcre2.CalloutReturn.ABORT

            callbacks[i] = candidate
            try:
                try:
                    matched = matcher.match(subject, offset)
                except Exception:
                    if error is not None:
                        raise error
                    raise
                if error is not None:
                    raise error
                if (matched is not None) != (result is not None):
                    raise AssertionError("Inconsistent reference candidate")
                return result
            finally:
                del callbacks[i]

        return walk(0, 0, {})

    return first


def trace_winner(traces):
    """Select the minimum valid trace without observing the production graph."""
    return min(traces, key=lambda name: (traces[name][0], name))


def reference_ranks(registry, overrides=None):
    """Independently order all proven constraints, including generated sources.

    Share the qualified language-proof primitives, not PriorityIndex's
    equivalence-class construction, representative comparisons or heap.
    Compare every pair; union proven equivalences, then select eligible
    classes directly. UNKNOWN contributes no strict constraint.
    """
    sources = {name: m.semantic_source for name, m in registry.entries.items()}
    raw = {name: m.raw_source for name, m in registry.entries.items()}
    names = sorted(sources)
    automata = {name: compile_regular(sources[name]) for name in names}
    overrides = overrides or {}

    def fallback(source):
        matched = re.fullmatch(r"((?:\(\?:)*)\.\*\??(\)*)", source)
        return matched is not None and len(matched[1]) == 3 * len(matched[2])

    parent = {name: name for name in names}

    def representative(name):
        while parent[name] != name:
            name = parent[name]
        return name

    strict = set()
    for left, right in combinations(names, 2):
        relation = ("EQUIVALENT" if sources[left] == sources[right] or
                    (fallback(sources[left]) and fallback(sources[right])) else
                    compare_regular(automata[left], automata[right]))
        if relation == "EQUIVALENT":
            first, second = sorted((representative(left), representative(right)))
            parent[second] = first
        elif relation == "STRICT_SUBSET":
            strict.add((left, right))
        elif relation == "STRICT_SUPERSET":
            strict.add((right, left))

    classes = {}
    for name in names:
        classes.setdefault(representative(name), []).append(name)
    incoming = {name: set() for name in classes}
    for child, superset in strict:
        first, second = representative(child), representative(superset)
        if first == second:
            raise AssertionError("Strict inclusion inside an equivalence class")
        incoming[second].add(first)

    def depends_on(name, target):
        pending = list(incoming[name])
        visited = set()
        while pending:
            current = pending.pop()
            if current == target:
                return True
            if current not in visited:
                visited.add(current)
                pending.extend(incoming[current])
        return False

    for child, union in sorted(union_inclusions(sources, raw)):
        if (union, child) in strict:
            raise AssertionError("Structural union contradicts strict proof")
        first, second = representative(child), representative(union)
        if first != second and not depends_on(first, second):
            incoming[second].add(first)

    policy = {}
    for name, members in classes.items():
        values = {overrides[member] for member in members if member in overrides}
        if len(values) > 1:
            raise AssertionError("Conflicting reference overrides")
        policy[name] = (-next(iter(values), 0), fallback(sources[name]), name)

    remaining = set(classes)
    ranks = {}
    while remaining:
        eligible = [name for name in remaining if not incoming[name] & remaining]
        if not eligible:
            raise AssertionError("Cycle in reference precedence constraints")
        chosen = min(eligible, key=policy.__getitem__)
        ranks.update({member: len(remaining) for member in classes[chosen]})
        remaining.remove(chosen)
    return ranks, {"definitions": len(names), "classes": len(classes),
                   "strict_pairs": len(strict), "class_constraints": sum(map(len, incoming.values()))}
