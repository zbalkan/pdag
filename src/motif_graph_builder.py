"""Conservative motif-first construction over validated Grok expressions.

Expose independent references, literal atoms and complete top-level groups. Keep the remaining
dependent expression intact when a safe boundary cannot be established.
Registry ranks are prepared before graph publication; C06 qualifies precedence.
"""
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
import re
from typing import Literal

from continuation_matcher import ContinuationMatcher
from grok_rule_compiler import (
    GrokRuleCompiler, _REFERENCE, _NATIVE, _OPTION, _GROUP, _class_end, _escape_end,
)
from motif_registry import InvalidRulebaseError, MotifRegistry, build_registry
from normalization_graph import Edge, FieldPath, GraphBuilder, NormalizationGraph, literal_matcher
from search_budget import DEFAULT_MAX_DEPTH


@dataclass(frozen=True, slots=True)
class Part:
    kind: Literal["literal", "motif", "composite"]
    source: str
    motif: str = ""
    terminal: bool = True


_META = frozenset(r"\.^$|?*+()[]{}")
_ESCAPED_LITERAL = {char: char for char in _META}
_ESCAPED_LITERAL.update(t="\t", n="\n", r="\r", f="\f", a="\a", e="\x1b")


def _top_level_alternation(source: str) -> bool:
    """Inspect validated raw syntax without interpreting lexical islands."""
    depth = i = 0
    while i < len(source):
        char = source[i]
        if char == "\\":
            i = _escape_end(source, i)
            continue
        if char == "[":
            i = _class_end(source, i)
            continue
        if source.startswith("(?#", i):
            i = source.index(")", i + 3) + 1
            continue
        if (reference := _REFERENCE.match(source, i)) is not None:
            i = reference.end()
            continue
        if char == "(":
            depth += 1
            if (native := _NATIVE.match(source, i)) is not None:
                i = native.end()
                continue
        elif char == ")":
            depth -= 1
        elif char == "|" and depth == 0:
            return True
        i += 1
    return False


_QUANTIFIER = re.compile(r"(?:[?*+]|\{[0-9]+(?:,[0-9]*)?\})[?+]?")

def _group_end(source: str, start: int) -> int | None:
    """Find one complete group, including nested lexical islands.

    Unscoped option settings are not groups and cannot be relocated.
    Keep the entire atom and its quantifier together.
    """
    option = _OPTION.match(source, start)
    if source.startswith("(?#", start) or (option is not None and option[1] == ")"):
        return None
    depth = 0
    i = start
    while i < len(source):
        if source[i] == "\\":
            i = _escape_end(source, i)
            continue
        if source[i] == "[":
            i = _class_end(source, i)
            continue
        if source.startswith("(?#", i):
            i = source.index(")", i + 3) + 1
            continue
        if (reference := _REFERENCE.match(source, i)) is not None:
            i = reference.end()
            continue
        if source[i] == "(":
            if (option := _OPTION.match(source, i)) is not None:
                if option[1] == ":":
                    depth += 1
                i = option.end()
                continue
            depth += 1
            if (native := _NATIVE.match(source, i)) is not None:
                i = native.end()
                continue
            if (group := _GROUP.match(source, i)) is not None:
                i = group.end()
                continue
        elif source[i] == ")":
            depth -= 1
            if depth == 0:
                end = i + 1
                quantifier = _QUANTIFIER.match(source, end)
                return quantifier.end() if quantifier is not None else end
        i += 1
    return None


def decompose(raw: str, expanded: str) -> tuple[Part, ...]:
    """Plan a validated rule; preserve unsupported boundaries as composites.

    Match-start assertions anywhere in the expanded rule prevent relocation.
    Top-level alternation requires a single expression. Scoped constructs in
    referenced definitions stay inside the reference matcher. Reserve a native
    invocation for the remaining suffix when the default depth would be exceeded.
    """
    if not raw:
        return ()
    if r"\G" in expanded or _top_level_alternation(raw):
        return (Part("composite", raw),)

    parts = []
    native_count = 0
    last_native_boundary = None
    i = 0
    while i < len(raw):
        if (reference := _REFERENCE.match(raw, i)) is not None:
            part = Part("motif", reference[0], reference[1])
            end = reference.end()
        elif raw[i] == "(" and (group_end := _group_end(raw, i)) is not None:
            end = group_end
            part = Part("composite", raw[i:end], terminal=False)
        elif raw[i] == "\\" and raw[i+1:i+2] in _ESCAPED_LITERAL:
            part = Part("literal", _ESCAPED_LITERAL[raw[i+1]])
            end = i + 2
        elif raw[i] not in _META:
            part = Part("literal", raw[i])
            end = i + 1
        else:
            break

        # A quantifier may follow ignored syntax (including isolated \E
        # and empty \Q\E) or an option setting. Retain the preceding atom
        # rather than relocating such a suffix.
        option = _OPTION.match(raw, end)
        if (raw[end:end+1] in ("*", "+", "?", "{")
                or raw.startswith(("(?#", r"\E", r"\Q\E"), end)
                or option is not None and option[1] == ")"):
            break
        if part.kind != "literal":
            native_count += 1
            if native_count == DEFAULT_MAX_DEPTH:
                last_native_boundary = (len(parts), i)
            elif native_count > DEFAULT_MAX_DEPTH:
                break
        parts.append(part)
        i = end

    if i < len(raw):
        # Reserve one native invocation for the intact remaining expression.
        # Use the original source boundary, not reconstructed literal text.
        if native_count >= DEFAULT_MAX_DEPTH:
            assert last_native_boundary is not None
            length, i = last_native_boundary
            del parts[length:]
        parts.append(Part("composite", raw[i:]))
    if parts and parts[-1].kind == "composite":
        parts[-1] = replace(parts[-1], terminal=True)
    return tuple(parts)


def _conflict(left: FieldPath, right: FieldPath) -> bool:
    """Equal paths and scalar/object prefix overlaps can reject extraction."""
    length = min(len(left), len(right))
    return left[:length] == right[:length]


def _failure_reusable(graph: NormalizationGraph,
                      incoming: Mapping[int, tuple[FieldPath, ...]]) -> frozenset[int]:
    """Qualify failure reuse only for the production trie and known captures.

    Incoming metadata retains capture occurrences, including duplicates.
    Downstream unions need only distinct paths: mutually exclusive branches
    may over-restrict eligibility, but cannot make an unsafe node eligible.
    """
    ancestors: dict[int, tuple[FieldPath, ...]] = {0: ()}
    inconsistent: set[int] = set()
    order = [0]
    for node in order:
        for edge in graph.nodes[node].edges:
            child = edge.target
            if child in ancestors or child not in incoming:
                return frozenset()
            paths = ancestors[node]
            for path in incoming[child]:
                if node in inconsistent or child in inconsistent or any(
                    _conflict(path, previous) for previous in paths
                ):
                    inconsistent.add(child)
                paths += (path,)
            if node in inconsistent:
                inconsistent.add(child)
            ancestors[child] = paths
            order.append(child)
    if len(order) != len(graph.nodes):
        return frozenset()

    downstream: dict[int, set[FieldPath]] = {}
    reusable = set()
    for node in reversed(order):
        paths: set[FieldPath] = set()
        for edge in graph.nodes[node].edges:
            paths.update(incoming[edge.target])
            paths.update(downstream[edge.target])
        downstream[node] = paths
        if node not in inconsistent and not any(
            _conflict(ancestor, descendant)
            for ancestor in ancestors[node] for descendant in paths
        ):
            reusable.add(node)
    return frozenset(reusable)


def build_motif_graph(
    base: Mapping[str, str], complex_: Mapping[str, str],
    entrypoints: Iterable[str], *, overrides: Mapping[str, int] | None = None,
) -> tuple[NormalizationGraph, MotifRegistry]:
    """Compile explicit entrypoints into a shared immutable prefix DAG."""
    base, complex_ = dict(base), dict(complex_)
    definitions = base | complex_
    selected = tuple(entrypoints)
    if len(set(selected)) != len(selected) or set(selected) - definitions.keys():
        raise InvalidRulebaseError("Duplicate or unknown normalization entrypoint")
    plans = {}
    try:
        compiler = GrokRuleCompiler(base, complex_)
        for name in sorted(selected):
            rule = compiler.compile_rule(name, jit=False)
            plans[name] = decompose(definitions[name], rule.source)
    except ValueError as exc:
        raise InvalidRulebaseError(str(exc)) from exc

    # Allocate deterministic, collision-free generated identities before ranks.
    composite_names = {}
    used = set(definitions)
    serial = 0
    for source in sorted({p.source for path in plans.values() for p in path
                          if p.kind == "composite"}):
        while True:
            name = f"C05_COMPOSITE_{serial:06d}"
            serial += 1
            if name not in used:
                break
        used.add(name)
        composite_names[source] = name
    registry = build_registry(base, complex_, selected,
                              generated={name: source for source, name in composite_names.items()},
                              overrides=overrides)
    literal_rank = max((entry.rank for entry in registry.entries.values()), default=0) + 1
    synthetic = "C05_FRAGMENT"
    while synthetic in used:
        synthetic += "_"

    builder = GraphBuilder()
    transitions = {}
    matchers = {}
    incoming = {}
    for name, path in plans.items():
        node = 0
        for part in path:
            key = (node, part)
            if key not in transitions:
                if part not in matchers:
                    if part.kind == "literal":
                        rank = literal_rank
                        matcher = literal_matcher(part.source)
                        captures = ()
                    elif part.kind == "composite":
                        entry = registry.entries[composite_names[part.source]]
                        rank = entry.rank
                        captures = entry.compiled.captures
                        matcher = ContinuationMatcher(entry.compiled.source,
                                                      entry.compiled.captures, terminal=part.terminal)
                    else:
                        rank = registry.entries[part.motif].rank
                        fragment = GrokRuleCompiler(base, complex_ | {synthetic: part.source})
                        compiled = fragment.compile_rule(synthetic, jit=False)
                        captures = compiled.captures
                        matcher = ContinuationMatcher(compiled.source, captures)
                    matchers[part] = rank, matcher, tuple(c.path for c in captures)
                rank, matcher, paths = matchers[part]
                target = builder.add_node()
                incoming[target] = paths
                order_key = (part.kind, part.source)
                if part.kind == "composite" and not part.terminal:
                    order_key += ("continuing",)
                builder.add_edge(node, Edge(target, rank, order_key, matcher))
                transitions[key] = target
            node = transitions[key]
        builder.mark_accepting(node, name)
    graph = builder.freeze()
    return NormalizationGraph(graph.nodes, _failure_reusable(graph, incoming)), registry
