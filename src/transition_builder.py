"""Conservative literal-prefix sharing; dependent regex suffixes stay intact.

Precedence is local to sibling branches. Extraction-sensitive backtracking
remains P06.
"""
from collections.abc import Iterable, Mapping
import re

from grok_rule_compiler import CompiledRule, _class_end
from priority import PriorityIndex
from regular_relations import compile_regular
from normalization_graph import Edge, GraphBuilder, NormalizationGraph, literal_matcher
from regex_transition import terminal_regex_matcher


def split_prefix(rule: CompiledRule) -> tuple[str, str]:
    """Extract only an unconditional, case-sensitive ASCII literal prefix.

    Reject splitting around any alternation or start-offset assertion,
    including lexical false positives. Leave the quantified atom in the
    suffix. All captures and regex context remain in the terminal composite.
    """
    source = rule.source
    if "|" in source or r"\G" in source:
        return "", source
    match = re.match(r"[A-Za-z0-9 _:/,;=@!%-]+", source)
    end = match.end() if match else 0
    if end and source[end:end + 1] in ("*", "+", "?", "{"):
        end -= 1
    return source[:end], source[end:]


def _proof_source(source: str) -> str:
    """Project named captures only in a conservative lexical subset.

    The proof concerns textual acceptance, not extraction equivalence.
    Escapes and comments disable projection; character classes are copied intact.
    """
    if "\\" in source or "(?#" in source:
        return source
    parts = []
    i = 0
    while i < len(source):
        if source[i] == "[":
            end = _class_end(source, i)
            parts.append(source[i:end])
            i = end
            continue
        capture = re.match(r"\(\?<g[0-9]+>", source[i:]) if source[i] == "(" else None
        if capture:
            parts.append("(?:")
            i += capture.end()
        else:
            parts.append(source[i])
            i += 1
    return "".join(parts)


def _branch_source(rules: list[CompiledRule], key: str) -> str:
    sources = sorted({_proof_source(rule.source) for rule in rules})
    if len(sources) == 1:
        source = sources[0]
        if source.startswith(r"\b") and source.endswith(r"\b"):
            return "(?!)#opaque:" + key
        return source
    # Only union independently supported expressions. Unsupported branches
    # are represented by a distinct opaque token outside the proof grammar.
    # This token is never passed to PCRE2 or used as a runtime matcher.
    size = sum(len(source) + 5 for source in sources)
    if size <= 4096 and all(not (source.startswith(r"\b") and source.endswith(r"\b"))
                            and compile_regular(source) is not None
                            for source in sources):
        return "(?:" + "|".join(f"(?:{source})" for source in sources) + ")"
    return "(?!)#opaque:" + key


def build_prefix_graph(
    rules: Iterable[CompiledRule],
    overrides: Mapping[tuple[str, str, str], int] | None = None,
) -> NormalizationGraph:
    """Rank sibling branches using complete-rule textual languages.

    Overrides identify (literal prefix, edge kind, edge value). Literal
    edges use their character; terminal edges use the compiled rule name.
    Ranks are local, not global scores. Equivalent languages retain
    separate edges and capture metadata. Names break policy ties only.
    """
    builder = GraphBuilder()
    prefixes: dict[tuple[int, str], int] = {}
    pending: dict[int, dict[tuple[str, str], tuple[Edge, list[CompiledRule]]]] = {}
    paths = {0: ""}
    seen: set[str] = set()
    preferences = dict(overrides or {})
    if any(type(value) is not int for value in preferences.values()):
        raise ValueError("Priority overrides must be integers")

    def record(node: int, edge: Edge, rule: CompiledRule) -> None:
        siblings = pending.setdefault(node, {})
        _, members = siblings.setdefault(edge.order_key, (edge, []))
        members.append(rule)

    for rule in sorted(rules, key=lambda rule: rule.name):
        if rule.name in seen:
            raise ValueError(f"Duplicate compiled rule: {rule.name}")
        seen.add(rule.name)
        prefix, suffix = split_prefix(rule)
        node = 0
        for char in prefix:
            key = (node, char)
            if key not in prefixes:
                target = builder.add_node()
                prefixes[key] = target
                paths[target] = paths[node] + char
            target = prefixes[key]
            record(node, Edge(target, 0, ("literal", char),
                              literal_matcher(char)), rule)
            node = target
        target = builder.add_node(accepting=True)
        record(node, Edge(target, 0, ("terminal", rule.name),
                          terminal_regex_matcher(suffix, rule.captures)), rule)

    for node, siblings in pending.items():
        local = {}
        patterns = {}
        # Ordinal keys preserve the canonical literal-before-terminal tie
        # policy, independent of rule insertion order.
        ordered = sorted(siblings)
        for i, key in enumerate(ordered):
            name = f"{i:012d}"
            _, members = siblings[key]
            preference = (paths[node], *key)
            if preference in preferences:
                local[name] = preferences.pop(preference)
            if len(ordered) > 1:
                patterns[name] = _branch_source(members, name)
        ranks = (PriorityIndex().bulk_build(patterns, local)
                 if len(ordered) > 1 else {"000000000000": 1})
        for i, key in enumerate(ordered):
            edge, _ = siblings[key]
            builder.add_edge(node, Edge(edge.target, ranks[f"{i:012d}"],
                                        edge.order_key, edge.matcher))
    if preferences:
        raise ValueError("Priority override refers to an unknown transition")
    return builder.freeze()
