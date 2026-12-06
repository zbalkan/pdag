"""V09 failure reuse: compare qualified caching with exhaustive traversal.

Work counters, not wall-clock timings, are the primary evidence. The Nagios
definition is a corpus regression, not a format-specific optimization target.
"""
import json
import sys
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from unittest.mock import patch
import unittest
from pathlib import Path

from motif_graph_builder import build_motif_graph, _failure_reusable
from normalization_graph import Edge, GraphBuilder, literal_matcher
from reference_normalizer import CompleteRule
from rule_loader import RuleLoader
from search_budget import NormalizationResourceError, SearchBudget


ROOT = Path(__file__).resolve().parents[1]


def observe(graph, subject):
    budget = SearchBudget()
    try:
        record = graph.normalize_with_rule(subject, budget=budget)
        outcome = "no-match" if record is None else "match"
    except NormalizationResourceError as exc:
        outcome = "resource-error"
        record = None
        error = str(exc)
    else:
        error = None
    return {"length": len(subject), "calls": budget.calls,
            "events": budget.events, "depth": budget.depth,
            "outcome": outcome, "error": error, "record": record,
            "cache_entries": budget.failure_cache_entries,
            "cache_hits": budget.failure_cache_hits}


class FailureReuseTests(unittest.TestCase):
    def test_static_eligibility(self):
        base = {"DATA": ".*?", "EMPTY": ""}
        cases = (
            ("%{DATA:a}%{DATA:b}%{EMPTY:c}", (True, True, True, True)),
            ("%{DATA:x}%{DATA:x}%{EMPTY:tail}", (True, False, False, False)),
            ("%{DATA:a}%{DATA:[a][b]}%{EMPTY:tail}", (True, False, False, False)),
            ("%{DATA:[a][b]}%{DATA:[a][c]}", (True, True, True)),
            ("%{DATA:x}!", (True, True, True)),
        )
        for raw, expected in cases:
            with self.subTest(raw=raw):
                graph, _ = build_motif_graph(base, {"R": raw}, ("R",))
                self.assertEqual(tuple(i in graph.failure_reusable
                                       for i in range(len(graph.nodes))), expected)

    def test_composite_capture_occurrences_and_branches(self):
        base = {"DATA": ".*?"}
        rules = {"A": "%{DATA:x}a", "B": "%{DATA:x}(?:%{DATA:x})",
                 "C": "%{DATA:y}b"}
        graph, _ = build_motif_graph(base, rules, rules)
        reverse, _ = build_motif_graph(base, rules, reversed(rules))
        self.assertEqual(graph.failure_reusable, reverse.failure_reusable)
        for edge in graph.nodes[0].edges:
            if edge.order_key[1] == "%{DATA:x}":
                self.assertNotIn(edge.target, graph.failure_reusable)
                for child in graph.nodes[edge.target].edges:
                    if child.order_key[0] == "composite":
                        self.assertNotIn(child.target, graph.failure_reusable)
                    else:
                        self.assertIn(child.target, graph.failure_reusable)
            else:
                self.assertIn(edge.target, graph.failure_reusable)
        # Multiple capture occurrences inside one composite must not collapse.
        composite, _ = build_motif_graph(base,
            {"R": "(?:%{DATA:x}%{DATA:x})"}, ("R",))
        self.assertEqual(composite.failure_reusable, frozenset({0}))

    def test_unqualified_graphs_abstain(self):
        builder = GraphBuilder()
        a = builder.add_node()
        b = builder.add_node()
        end = builder.add_node(rule="R")
        for source, target, key in ((0, a, "a"), (0, b, "b"),
                                    (a, end, "c"), (b, end, "d")):
            builder.add_edge(source, Edge(target, 1, (key,), literal_matcher(key)))
        graph = builder.freeze()
        self.assertFalse(graph.failure_reusable)
        self.assertFalse(_failure_reusable(graph, {a: (), b: (), end: ()}))
        self.assertFalse(_failure_reusable(graph, {}))

    def test_synthetic_partition_growth(self):
        observations = []
        for count in (2, 3, 4):
            raw = ";".join(f"%{{DATA:f{i}}}" for i in range(count)) + ";END"
            graph, registry = build_motif_graph({"DATA": ".*?"}, {"R": raw}, ("R",))
            rule = registry.entries["R"].compiled
            oracle = CompleteRule(rule.source, rule.captures, jit=False)
            rows = []
            for fields in (4, 8, 12):
                subject = ";".join(["x"] * fields)
                self.assertIsNone(oracle.first_valid_record(subject))
                row = observe(graph, subject)
                self.assertEqual(row["outcome"], "no-match", row)
                self.assertEqual(row["depth"], 0)
                uncached = observe(replace(graph, failure_reusable=frozenset()), subject)
                self.assertEqual(row["record"], uncached["record"])
                self.assertEqual(uncached["outcome"], "no-match")
                self.assertLessEqual(row["calls"], uncached["calls"])
                self.assertLessEqual(row["events"], uncached["events"])
                row["uncached_calls"] = uncached["calls"]
                row["uncached_events"] = uncached["events"]
                rows.append(row)
            self.assertLess(rows[0]["calls"], rows[-1]["calls"])
            self.assertGreater(rows[-1]["cache_hits"], 0)
            observations.append({"motifs": count, "subjects": rows})
            valid = ";".join(["x"] * count) + ";END"
            self.assertEqual(graph.normalize(valid), {f"f{i}": "x" for i in range(count)})
        self.assertLess(observations[0]["subjects"][-1]["calls"],
                        observations[-1]["subjects"][-1]["calls"])
        print("V09_SYNTHETIC " + json.dumps(observations, sort_keys=True), flush=True)

    def test_reported_corpus_workload(self):
        loader = RuleLoader(str(ROOT / "patterns"), False)
        base, complex_ = loader.load()
        self.assertFalse(loader.errors, loader.errors)
        name = "NAGIOS_SERVICE_ALERT"
        graph, registry = build_motif_graph(base, complex_, (name,))
        rule = registry.entries[name].compiled
        oracle = CompleteRule(rule.source, rule.captures, jit=False)
        self.assertEqual(graph.failure_reusable, frozenset(range(len(graph.nodes))))
        observations = []
        for fields in (10, 20, 30, 40):
            subject = "SERVICE ALERT: " + ";".join(["x"] * fields)
            self.assertIsNone(oracle.first_valid_record(subject))
            row = observe(graph, subject)
            self.assertEqual(row["outcome"], "no-match", row)
            self.assertGreater(row["cache_hits"], 0)
            self.assertLess(row["calls"], 1029 if fields == 10 else 17429 if fields == 20 else 91704 if fields == 30 else 100000)
            self.assertEqual(row["depth"], 0)
            observations.append(row)
        # Keep the qualified baseline as an explicit uncached control.
        uncached = replace(graph, failure_reusable=frozenset())
        baseline = observe(uncached, "SERVICE ALERT: " + ";".join(["x"] * 40))
        self.assertEqual(baseline["outcome"], "resource-error", baseline)
        self.assertEqual(baseline["calls"], SearchBudget().max_calls)
        self.assertEqual(baseline["cache_entries"], 0)
        valid = "SERVICE ALERT: host;service;OK;HARD;1;message"
        self.assertIsNotNone(oracle.first_valid_record(valid))
        self.assertEqual(graph.normalize(valid), oracle.first_valid_record(valid))
        print("V09_CORPUS " + json.dumps(observations, sort_keys=True), flush=True)

    def test_cache_saturation_and_resource_recovery(self):
        graph, _ = build_motif_graph({"DATA": ".*?"}, {
            "R": "%{DATA:a};%{DATA:b};%{DATA:c};END"}, ("R",))
        subject = ";".join(["x"] * 8)
        uncached = observe(replace(graph, failure_reusable=frozenset()), subject)
        with patch("normalization_graph._MAX_FAILURE_CACHE_ENTRIES", 2):
            limited = observe(graph, subject)
        self.assertEqual(limited["outcome"], "no-match")
        self.assertEqual(limited["cache_entries"], 2)
        self.assertLessEqual(limited["calls"], uncached["calls"])
        for budget in (SearchBudget(max_calls=5), SearchBudget(max_events=5),
                       SearchBudget(max_depth=1)):
            with self.assertRaises(NormalizationResourceError):
                graph.normalize_with_rule(subject, budget=budget)
            self.assertEqual(budget.depth, 0)
        self.assertIsNone(graph.normalize(subject))
        self.assertEqual(graph.normalize("x;y;z;END"), {"a": "x", "b": "y", "c": "z"})

    def test_concurrent_cached_and_uncached_results(self):
        base = {"DATA": ".*?", "INT": "[0-9]+", "EMPTY": ""}
        rules = {"A": "%{DATA:a};%{DATA:b};%{INT:n:int}",
                 "B": "%{DATA:a};%{DATA:b};END",
                 "C": "%{DATA:x}%{DATA:x}%{EMPTY:tail}!"}
        graph, _ = build_motif_graph(base, rules, rules)
        uncached = replace(graph, failure_reusable=frozenset())
        subjects = ["x;y;1", "x;y;END", "aa!", "x;y;z;bad", ";;2", "!", ""] * 8
        expected = [uncached.normalize_with_rule(s) for s in subjects]
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(graph.normalize_with_rule, subjects)), expected)

    def test_cache_memory_profile(self):
        # Measure Python allocations during traversal, not graph construction.
        # This is not a native heap or process RSS measurement.
        graph, _ = build_motif_graph({"DATA": ".*?"}, {
            "R": "%{DATA:a};%{DATA:b};%{DATA:c};%{DATA:d};END"}, ("R",))
        subject = ";".join(["x"] * 16)
        observations = {}
        for label, variant in (
            ("uncached", replace(graph, failure_reusable=frozenset())),
            ("cached", graph),
        ):
            tracemalloc.start()
            try:
                row = observe(variant, subject)
                _, peak = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            self.assertEqual(row["outcome"], "no-match", row)
            observations[label] = {**row, "python_peak_bytes": peak}
        self.assertGreater(observations["cached"]["cache_hits"], 0)
        self.assertLess(observations["cached"]["calls"], observations["uncached"]["calls"])
        # Independent storage sizing at the configured cap. Include the set
        # and tuple objects; integer referents may be shared and are excluded.
        entries = {(i // 1000, i % 1000) for i in range(100_000)}
        observations["capacity_sample"] = {
            "entries": len(entries),
            "set_and_tuple_bytes": sys.getsizeof(entries) + sum(map(sys.getsizeof, entries)),
        }
        print("V09_MEMORY " + json.dumps(observations, sort_keys=True), flush=True)

    def test_ancestor_conflict_counterexample(self):
        # An empty tail forces both repeated fields to consume the subject
        # prefix, so conflicting and valid arrivals share the same offset.
        constrained = "%{DATA:x}%{DATA:x}%{EMPTY:tail}!"
        graph, registry = build_motif_graph({"DATA": ".*?", "EMPTY": ""},
                                          {"R": constrained}, ("R",))
        rule = registry.entries["R"].compiled
        oracle = CompleteRule(rule.source, rule.captures, jit=False)
        self.assertEqual(oracle.first_valid_record("aa!"), {"x": "a", "tail": ""})
        self.assertEqual(graph.normalize_with_rule("aa!"), ("R", {"x": "a", "tail": ""}))
        # Independent finite counterexample to the proposed cache key.
        # Both arrivals reach the tail at offset 2; only the second can
        # materialize. The downstream path 'tail' is disjoint from 'x'.
        arrivals = [("", "aa"), ("a", "a")]
        failed = set()
        uncached = []
        cached = []
        for left, right in arrivals:
            key = ("tail", len(left) + len(right))
            success = left == right
            uncached.append(success)
            if key in failed:
                cached.append(False)
            else:
                cached.append(success)
                if not success:
                    failed.add(key)
        self.assertEqual(uncached, [False, True])
        self.assertEqual(cached, [False, False])
