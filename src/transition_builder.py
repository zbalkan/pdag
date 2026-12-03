"""Conservative literal-prefix sharing; dependent regex suffixes stay intact.

This construction does not establish inter-rule precedence (P04) or
extraction-sensitive backtracking (P06).
"""
from collections.abc import Iterable
import re

from grok_rule_compiler import CompiledRule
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


def build_prefix_graph(rules: Iterable[CompiledRule]) -> NormalizationGraph:
    """Build a deterministic literal trie with intact terminal composites.

    The zero priorities are construction placeholders, not a preferred-rule
    policy. Each terminal composite retains its own capture metadata.
    """
    builder = GraphBuilder()
    prefixes: dict[tuple[int, str], int] = {}
    seen: set[str] = set()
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
                builder.add_edge(node, Edge(target, 0, ("literal", char),
                                            literal_matcher(char)))
                prefixes[key] = target
            node = prefixes[key]
        target = builder.add_node(accepting=True)
        builder.add_edge(node, Edge(target, 0, ("terminal", rule.name),
                                    terminal_regex_matcher(suffix, rule.captures)))
    return builder.freeze()
