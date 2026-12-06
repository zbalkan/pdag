"""C09: compare qualified outcomes, not interchangeable winner policies.

Run with PYTHONPATH=src. All graph modes use the same production matcher,
extraction and resource accounting; the sequential control directly invokes
the same terminal native matcher. Simple precedence is a test control, not a
permitted production policy. Timings on shared runners are diagnostic only.
"""
from collections import Counter
from dataclasses import replace
import gc
import json
from statistics import median
from time import perf_counter_ns
import tracemalloc
from unittest.mock import patch

from continuation_matcher import ContinuationMatcher
from grok_rule_compiler import GrokRuleCompiler
from motif_graph_builder import build_motif_graph
from normalization_graph import Edge, GraphBuilder, Node, literal_matcher, materialize
from priority import PriorityIndex
from reference_normalizer import CompleteRule
from reference_precedence import make_rule_trace, trace_winner
from rule_loader import RuleLoader
from search_budget import NormalizationResourceError, SearchBudget
from test_canonical_grammar import record_key
from test_integrated_normalization import ENTRYPOINTS as CORPUS, cases as corpus_cases
from test_production_family import family_cases
from test_zeek_family import ENTRYPOINTS as FAMILY
from test_zeek_motif_pilot import ROOT
from transition_builder import split_prefix


MODES = ("whole", "independent", "literal_prefix", "shared_simple",
         "shared_ranked", "production")


def measured_init(make):
    gc.collect()
    start = perf_counter_ns()
    result = make()
    elapsed = perf_counter_ns() - start
    return result, elapsed / 1e6


def build_ranked(base, complex_, names, simple=False):
    # Instrument initialization phases only, not the hot normalization path.
    stats = Counter()
    compile_rule = GrokRuleCompiler.compile_rule
    bulk_build = PriorityIndex.bulk_build

    def compile_timed(self, *args, **kwargs):
        start = perf_counter_ns()
        try:
            return compile_rule(self, *args, **kwargs)
        finally:
            stats["compile_ns"] += perf_counter_ns() - start
            stats["compile_calls"] += 1

    def rank_timed(self, patterns, *args, **kwargs):
        start = perf_counter_ns()
        try:
            if simple:
                return dict.fromkeys(patterns, 1)
            return bulk_build(self, patterns, *args, **kwargs)
        finally:
            stats["rank_ns"] += perf_counter_ns() - start

    with patch.object(GrokRuleCompiler, "compile_rule", compile_timed), \
            patch.object(PriorityIndex, "bulk_build", rank_timed):
        (graph, registry), total = measured_init(
            lambda: build_motif_graph(base, complex_, names))
    return graph, registry, {"total_ms": total,
                             "compile_ms": stats["compile_ns"] / 1e6,
                             "compile_calls": stats["compile_calls"],
                             "rank_ms": stats["rank_ns"] / 1e6,
                             "other_ms": max(0, total - (stats["compile_ns"] + stats["rank_ns"]) / 1e6)}


def compile_selected(base, complex_, names):
    compiler = GrokRuleCompiler(base, complex_)
    return [compiler.compile_rule(name, jit=False) for name in sorted(names)]


def sequential(rules):
    matchers = [(r.name, ContinuationMatcher(r.source, r.captures, terminal=True)) for r in rules]

    def run(subject, budget):
        for name, matcher in matchers:
            result = None

            def accept(candidate):
                nonlocal result
                result = materialize(candidate.assignments)
                return result is not None

            if matcher.visit(subject, 0, budget, accept):
                return name, result
        return None

    return run, {"nodes": None, "edges": None, "matchers": len(matchers)}


def prefix_graph(rules):
    # Historical conservative split, but use extraction-valid native
    # continuations rather than the historical single-result suffix matcher.
    builder = GraphBuilder()
    shared = {}
    for rule in rules:
        prefix, suffix = split_prefix(rule)
        node = 0
        for char in prefix:
            key = (node, char)
            if key not in shared:
                target = builder.add_node()
                builder.add_edge(node, Edge(target, 2, ("literal", char), literal_matcher(char)))
                shared[key] = target
            node = shared[key]
        target = builder.add_node(rule=rule.name)
        builder.add_edge(node, Edge(target, 1, ("terminal", rule.name),
                                    ContinuationMatcher(suffix, rule.captures, terminal=True)))
    return builder.freeze()


def independent_graph(graph):
    # Unshare the actual simple-order motif paths, retaining matcher objects.
    # Root branches are distinguished by rule name. No production topology
    # or rank changes; path and matcher-object sharing are different metrics.
    paths = {}
    pending = [(0, ())]
    while pending:
        node, path = pending.pop()
        for rule in graph.nodes[node].accepting:
            paths[rule] = path
        pending.extend((edge.target, path + (edge,)) for edge in graph.nodes[node].edges)
    builder = GraphBuilder()
    for name, path in sorted(paths.items()):
        node = 0
        for i, edge in enumerate(path):
            target = builder.add_node()
            key = edge.order_key + (name,) if i == 0 else edge.order_key
            builder.add_edge(node, replace(edge, target=target, order_key=key))
            node = target
        builder.mark_accepting(node, name)
    return builder.freeze()


def stats(graph):
    edges = [edge for node in graph.nodes for edge in node.edges]
    return {"nodes": len(graph.nodes), "edges": len(edges),
            "matchers": len({id(edge.matcher) for edge in edges}),
            "cache_eligible": len(graph.failure_reusable)}


def observe(run, subject):
    budget = SearchBudget()
    try:
        result = run(subject, budget)
        error = None
    except NormalizationResourceError as exc:
        result, error = None, str(exc)
    if budget.depth:
        raise AssertionError("Unbalanced native continuation depth")
    return (error, record_key(result)), {
        "calls": budget.calls, "events": budget.events, "peak_depth": budget.peak_depth,
        "cache_entries": budget.failure_cache_entries, "cache_hits": budget.failure_cache_hits,
        "resource_errors": int(error is not None),
    }


def key(result):
    return None, record_key(result)


def benchmark(base, complex_, names, cases, label, load_ms=0):
    ranked, registry, ranked_init = build_ranked(base, complex_, names)
    simple, _, simple_init = build_ranked(base, complex_, names, simple=True)
    rules, compile_ms = measured_init(lambda: compile_selected(base, complex_, names))
    (whole, whole_stats), whole_ms = measured_init(lambda: sequential(rules))
    prefix, prefix_ms = measured_init(lambda: prefix_graph(rules))
    independent, independent_ms = measured_init(lambda: independent_graph(simple))
    # Controls deliberately reuse the qualified decomposition and native
    # matchers. Exclude memoization except in the actual production mode.
    graphs = {"independent": independent, "literal_prefix": prefix,
              "shared_simple": replace(simple, failure_reusable=frozenset()),
              "shared_ranked": replace(ranked, failure_reusable=frozenset()),
              "production": ranked}
    runs = {"whole": whole} | {
        name: (lambda subject, budget, graph=graph:
               graph.normalize_with_rule(subject, budget=budget))
        for name, graph in graphs.items()}
    initialization = {
        "load_ms": load_ms, "selected_compile_ms": compile_ms,
        "whole_total_ms": compile_ms + whole_ms,
        "literal_prefix_total_ms": compile_ms + prefix_ms,
        "independent_total_ms": simple_init["total_ms"] + independent_ms,
        "independent_unshare_ms": independent_ms, "shared_simple": simple_init,
        "shared_ranked_and_production": ranked_init,
    }
    # Separate allocation instrumentation from the timing measurements.
    for name, make in (
        ("whole", lambda: sequential(compile_selected(base, complex_, names))),
        ("literal_prefix", lambda: prefix_graph(compile_selected(base, complex_, names))),
        ("shared_simple", lambda: build_ranked(base, complex_, names, simple=True)),
        ("production", lambda: build_motif_graph(base, complex_, names)),
    ):
        gc.collect()
        tracemalloc.start()
        try:
            value = make()
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        del value
        initialization[name + "_python_peak_bytes"] = peak
    refs = {r.name: CompleteRule(r.source, r.captures, jit=False) for r in rules}
    traces = {name: make_rule_trace(base, complex_, registry, name) for name in names}
    cohorts = {name: [] for name in ("success", "rejection", "ambiguity")}
    differences = {mode: [] for mode in MODES}
    observations = []
    for case_id, subject, golden in cases:
        eligible = {name: record for name, ref in refs.items()
                    if (record := ref.first_valid_record(subject)) is not None}
        if eligible:
            paths = {name: traces[name](subject) for name in eligible}
            for name, path in paths.items():
                if path is None or record_key(path[1]) != record_key(eligible[name]):
                    raise AssertionError(("reference trace", label, case_id, name))
            winner = trace_winner(paths)
            expected = (winner, eligible[winner])
        else:
            expected = None
        if golden is not None and record_key(expected) != record_key(golden):
            raise AssertionError(("golden", label, case_id, expected, golden))
        cohort = "ambiguity" if len(eligible) > 1 else "success" if eligible else "rejection"
        row = {"case": case_id, "subject": subject, "expected": key(expected),
               "cohort": cohort, "eligible": sorted(eligible), "work": {}}
        for mode, run in runs.items():
            actual, work = observe(run, subject)
            row["work"][mode] = work
            if actual != row["expected"]:
                differences[mode].append({"case": case_id, "cohort": cohort,
                                          "expected_rule": expected[0] if expected else None,
                                          "actual": actual})
                if mode in ("shared_ranked", "production"):
                    raise AssertionError(("qualified graph mismatch", label, case_id, mode, actual))
                if cohort != "ambiguity":
                    raise AssertionError(("control mismatch outside ambiguity", label, case_id, mode, actual))
        # Include only cases for which every mode produced the identical
        # exact rule identity and typed record. Report excluded cases.
        if not any(differences[m] and differences[m][-1]["case"] == case_id for m in MODES):
            cohorts[cohort].append(row)
        observations.append(row)

    summaries = {}
    for cohort, rows in cohorts.items():
        if not rows:
            continue
        work = {}
        timings = {mode: [] for mode in MODES}
        peaks = {}
        for mode in MODES:
            work[mode] = dict(sum((Counter(r["work"][mode]) for r in rows), Counter()))
            work[mode]["peak_depth"] = max(r["work"][mode]["peak_depth"] for r in rows)
            # Counter addition omits zero-valued fields; restore them.
            for field in ("calls", "events", "cache_entries", "cache_hits", "resource_errors"):
                work[mode].setdefault(field, 0)
            gc.collect()
            tracemalloc.start()
            try:
                for row in rows:
                    observe(runs[mode], row["subject"])
                _, peaks[mode] = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
        # Warmup above. Rotate mode order, identical input order and repeats.
        # Timing excludes JSON conversion, equivalence checks and tracing.
        for round_id in range(len(MODES)):
            for mode in MODES[round_id:] + MODES[:round_id]:
                run = runs[mode]
                start = perf_counter_ns()
                for _ in range(5):
                    for row in rows:
                        run(row["subject"], SearchBudget())
                timings[mode].append((perf_counter_ns() - start) / (5 * len(rows)) / 1000)
        summaries[cohort] = {"cases": len(rows), "work": work,
                             "median_us": {m: median(v) for m, v in timings.items()},
                             "samples_us": timings, "python_peak_bytes": peaks}
    return {"dataset": label, "cases": len(cases),
            "cohort_counts": dict(Counter(r["cohort"] for r in observations)),
            "initialization": initialization,
            "graph": {"whole": whole_stats} | {m: stats(g) for m, g in graphs.items()},
            "differences": differences, "equivalent_cohorts": summaries}


def stress():
    # Keep resource outcomes distinct from ordinary rejection. The existing
    # V09 combinatorial partition grammar uses the real production traversal.
    raw = ";".join(f"%{{DATA:f{i}}}" for i in range(4)) + ";END"
    graph, _ = build_motif_graph({"DATA": ".*?"}, {"R": raw}, ("R",))
    control = replace(graph, failure_reusable=frozenset())
    rows = []
    for fields in (4, 8, 16, 40):
        subject = ";".join(["x"] * fields)
        row = {"fields": fields}
        for mode, variant in (("ranked", control), ("production", graph)):
            actual, work = observe(lambda s, b: variant.normalize_with_rule(s, budget=b), subject)
            row[mode] = {"error": actual[0], **work}
            if actual[1] != record_key(None):
                raise AssertionError(("unexpected stress match", fields, mode))
        if row["production"]["error"] is not None:
            raise AssertionError(("cached stress exhausted", fields))
        rows.append(row)
    if not any(row["ranked"]["error"] for row in rows):
        raise AssertionError("Expected uncached budget exhaustion")
    return rows


def main():
    loader = RuleLoader(str(ROOT / "patterns"), False)
    (base, complex_), load_ms = measured_init(loader.load)
    if loader.errors:
        raise AssertionError(loader.errors)
    datasets = [
        ("zeek_bro", FAMILY, [(str(i), subject, None)
                              for i, (_, _, subject) in enumerate(family_cases())]),
        ("apache_bind_syslog", CORPUS, list(corpus_cases())),
    ]
    for label, names, cases in datasets:
        result = benchmark(base, complex_, names, cases, label, load_ms)
        print("C09_PERFORMANCE " + json.dumps(result, sort_keys=True), flush=True)
    # A deliberately shared literal prefix: unlike the corpus, this makes the
    # literal-prefix control a useful nontrivial structural comparison.
    names = tuple(f"RULE{i:02d}" for i in range(8))
    definitions = {name: f"event source service instance type{i:02d} %{{INT:n:int}}"
                   for i, name in enumerate(names)}
    cases = [(name, f"event source service instance type{i:02d} 42", (name, {"n": 42}))
             for i, name in enumerate(names)]
    cases += [("early", "not an event", None),
              ("late", "event source service instance type00 invalid", None)]
    print("C09_PERFORMANCE " + json.dumps(benchmark(
        {"INT": "[0-9]+"}, definitions, names, cases, "shared_literal"), sort_keys=True), flush=True)
    print("C09_STRESS " + json.dumps(stress(), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
