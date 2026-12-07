"""REG06–08: bounded procedural Grok compiler, research only.

No regex matcher execution. Existing field-path/conversion helpers are
reused to compare project extraction policy (they import PCRE2, but no
PCRE2 matching is performed here). Source compatibility is limited to
the independently qualified IR fragment.
"""
from dataclasses import dataclass
from graphlib import TopologicalSorter
from types import MappingProxyType

from grok_rule_compiler import _field_path
from normalization_graph import materialize
from regex_transition import convert
from pir_inventory import Unsupported
from pir_ir import Budget, candidates
from pir_registry import InterningLowerer
from pir_candidate_graph import compile_paths, matches


def unwrap(op):
    while op.kind == "capture" or (op.kind == "sequence" and len(op.children) == 1):
        op = op.children[0]
    return op


def scanner(op):
    op = unwrap(op)
    if op.kind == "set":
        return op.value, 1, 1
    if op.kind == "scan":
        mask, lo, hi, _ = op.value
        return mask, lo, hi
    return None


def strict_subset(left, right):
    """Sufficient inclusion proof, not a general language comparison."""
    a, b = scanner(left), scanner(right)
    if a is None or b is None:
        return False
    # Nonempty alphabet and a shared positive permitted length establish
    # a strict witness in the broader class. Empty-only scans are equal.
    return (a[1:] == b[1:] and a[2] != 0 and bool(a[0]) and a[0] < b[0])


class LocalOrder:
    def __init__(self):
        self.pairs = 0
        self.constraints = 0

    def __call__(self, items):
        # Only siblings compete. Preserve explicit preference among
        # currently eligible edges; never override a proven inclusion.
        deps = {i: set() for i in range(len(items))}
        for i, (_, a) in enumerate(items):
            for j in range(i):
                self.pairs += 1
                b = items[j][1]
                if strict_subset(a.motif, b.motif):
                    deps[j].add(i)
                    self.constraints += 1
                elif strict_subset(b.motif, a.motif):
                    deps[i].add(j)
                    self.constraints += 1
        sorter = TopologicalSorter(deps)
        sorter.prepare()
        ready = list(sorter.get_ready())
        result = []
        while ready:
            i = min(ready, key=lambda k: (items[k][0][0], k))
            ready.remove(i)
            result.append(items[i])
            sorter.done(i)
            ready.extend(sorter.get_ready())
        return result


def eligible_single_endpoint(nodes):
    """Identify graph occurrences with a proven disjoint continuation.

    Only greedy scans (possibly wrapped by capture/single-child sequence)
    with a mandatory next single-character predicate disjoint from the
    scan alphabet. No terminal at the target, no unknown alternatives.
    Return occurrence keys, never change the graph or shared descriptor.
    """
    eligible = set()
    for i, node in enumerate(nodes):
        for j, edge in enumerate(node.edges):
            op = unwrap(edge.motif)
            if op.kind != "scan" or op.value[3]:
                continue
            target = nodes[edge.target]
            if target.accepting or not target.edges:
                continue
            following = [unwrap(e.motif) for e in target.edges]
            if all(p.kind == "set" and not (p.value & op.value[0])
                   for p in following):
                eligible.add((i, j))
    return frozenset(eligible)


def spans_to_record(raw, text, bindings):
    assignments = []
    for (serial, _, _), start, end in raw:
        path, conversion = bindings[serial]
        try:
            value = convert(text[start:end].decode("ascii"), conversion)
        except ValueError:
            return None
        assignments.append((path, value))
    return materialize(tuple(assignments))


def capture_bindings(op):
    result = {}
    pending = [op]
    while pending:
        node = pending.pop()
        if node.kind == "capture":
            serial, field, conversion = node.value
            if conversion not in ("string", "int", "float"):
                raise Unsupported("unsupported conversion: " + conversion)
            try:
                path = _field_path(field)
            except ValueError as exc:
                raise Unsupported("unsupported extraction field: " + field) from exc
            result[serial] = (path, conversion)
        pending.extend(node.children)
    return MappingProxyType(result)


@dataclass(frozen=True, slots=True)
class Compiled:
    nodes: tuple
    roots: object
    bindings: object
    eligible: frozenset
    local_pairs: int
    local_constraints: int
    cached_base_variants: int
    base_cache_hits: int

    def normalize(self, text, *, specialize=False, budget=None):
        # Conversion is deferred to terminal candidates in this research
        # contract; exact production resource-error timing is not claimed.
        for rule, _, raw in matches(self.nodes, text, budget=budget,
                                     single_endpoint=self.eligible if specialize else frozenset()):
            record = spans_to_record(raw, text, self.bindings[rule])
            if record is not None:
                return rule, record
        return None


def compile_rules(definitions, entrypoints, *, preferences=None, local=False):
    if isinstance(entrypoints, str):
        raise ValueError("Explicit entrypoints required")
    names = tuple(entrypoints)
    if not names or len(set(names)) != len(names):
        raise ValueError("Missing or duplicate entrypoints")
    if set(names) - definitions.keys():
        raise ValueError("Unknown entrypoint")
    preferences = {} if preferences is None else dict(preferences)
    if preferences.keys() - set(names) or any(type(v) is not int for v in preferences.values()):
        raise ValueError("Invalid entrypoint preference")
    lowerer = InterningLowerer(definitions)
    roots, paths, bindings = {}, {}, {}
    for name in sorted(names):
        # Slots are local to the root rule; matching prefix slots may be
        # shared between rules with identical capture layouts.
        lowerer.serial = 0
        lowerer.remaining = 100_000
        root = lowerer.rule(name)
        roots[name] = root
        bindings[name] = capture_bindings(root)
        parts = root.children if root.kind == "sequence" else (root,)
        paths[name] = tuple((preferences.get(name, 0), part) for part in parts)
    order = LocalOrder() if local else None
    nodes = compile_paths(paths, order=order)
    return Compiled(nodes, MappingProxyType(roots), MappingProxyType(bindings),
                    eligible_single_endpoint(nodes), order.pairs if order else 0,
                    order.constraints if order else 0,
                    len(lowerer._compiled_base), lowerer.cache_hits)


def independent(root, text, bindings=None):
    if bindings is None:
        bindings = capture_bindings(root)
    budget = Budget()
    for end, raw in candidates(root, text, 0, budget):
        if end == len(text):
            record = spans_to_record(tuple(sorted(raw)), text, bindings)
            if record is not None:
                return record
    return None
