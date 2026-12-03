"""Reproducible P04 corpus experiment; run with PYTHONPATH=src.

Measures graph construction only, excluding rule compilation. Memory peaks
are Python allocations (tracemalloc), not PCRE2 native memory or RSS.
"""
from collections import Counter
import gc
import json
from pathlib import Path
from statistics import median
from time import perf_counter
import tracemalloc
from unittest.mock import patch

from grok_rule_compiler import GrokRuleCompiler
from rule_loader import RuleLoader
from transition_builder import build_prefix_graph
import priority


def main():
    loader = RuleLoader(str(Path(__file__).resolve().parents[1] / "patterns"),
                        verbose=False)
    base, complex_rules = loader.load()
    if loader.errors:
        raise RuntimeError(loader.errors)
    compiler = GrokRuleCompiler(base, complex_rules)
    rules, rejected = [], {}
    for name in sorted(complex_rules):
        try:
            rules.append(compiler.compile_rule(name))
        except ValueError as exc:
            rejected[name] = str(exc)
    if not rules:
        raise RuntimeError("No rules compiled")
    def canonical(self, patterns, overrides=None, **kwargs):
        return {name: len(patterns) - i
                for i, name in enumerate(sorted(patterns))}
    def measure(mode):
        durations = []
        for _ in range(3):
            gc.collect()
            start = perf_counter()
            graph = build_prefix_graph(rules)
            durations.append(perf_counter() - start)
            del graph
        gc.collect()
        tracemalloc.start()
        try:
            graph = build_prefix_graph(rules)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        return {"mode": mode, "seconds": durations,
                "median_seconds": median(durations), "python_peak_bytes": peak,
                "nodes": len(graph.nodes),
                "edges": sum(len(n.edges) for n in graph.nodes)}, graph
    with patch.object(priority.PriorityIndex, "bulk_build", canonical):
        baseline, first = measure("canonical")
    ranked, second = measure("inclusion")
    relations = Counter()
    grammar = Counter()
    original_compile = priority.compile_regular
    def classify(source):
        result = original_compile(source)
        grammar["supported" if result is not None else "unsupported"] += 1
        return result
    original = priority.compare_regular
    def count(left, right):
        result = original(left, right)
        relations[result] += 1
        return result
    with patch.object(priority, "compare_regular", count), patch.object(priority, "compile_regular", classify):
        build_prefix_graph(rules)
    changes = []
    prefixes = {0: ""}
    for i, node in enumerate(first.nodes):
        for edge in node.edges:
            if edge.order_key[0] == "literal":
                prefixes[edge.target] = prefixes[i] + edge.order_key[1]
    for i, (a, b) in enumerate(zip(first.nodes, second.nodes)):
        before = [e.order_key for e in a.edges]
        after = [e.order_key for e in b.edges]
        if before != after:
            changes.append({"prefix": prefixes.get(i), "before": before,
                            "after": after,
                            "ranked_priorities": [(e.order_key, e.priority) for e in b.edges]})
    print("P04_CORPUS " + json.dumps({
        "complex_rules": len(complex_rules), "compiled": len(rules),
        "rejected": rejected, "baseline": baseline, "ranked": ranked,
        "proof_calls": dict(relations), "grammar_builds": dict(grammar), "changed_adjacencies": len(changes), "changes": changes,
        "branching_nodes": sum(len(n.edges) > 1 for n in second.nodes),
    }, sort_keys=True))


if __name__ == "__main__":
    main()
