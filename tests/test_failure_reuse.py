"""V09 baseline: reproduce repeated exploration before implementing failure reuse.

Work counters, not wall-clock timings, are the primary evidence. The Nagios
definition is a corpus regression, not a format-specific optimization target.
"""
import json
import unittest
from pathlib import Path

from motif_graph_builder import build_motif_graph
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
            "outcome": outcome, "error": error, "record": record}


class FailureReuseBaselineTests(unittest.TestCase):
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
                rows.append(row)
            self.assertLess(rows[0]["calls"], rows[-1]["calls"])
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
        observations = []
        for fields in (10, 20, 30, 40):
            subject = "SERVICE ALERT: " + ";".join(["x"] * fields)
            self.assertIsNone(oracle.first_valid_record(subject))
            row = observe(graph, subject)
            self.assertIn(row["outcome"], ("no-match", "resource-error"))
            self.assertEqual(row["depth"], 0)
            observations.append(row)
        # Reproduction evidence, not a permanent requirement that the engine
        # exhaust resources. The correction will replace this expectation.
        self.assertEqual(observations[-1]["outcome"], "resource-error", observations)
        self.assertEqual(observations[-1]["calls"], SearchBudget().max_calls)
        valid = "SERVICE ALERT: host;service;OK;HARD;1;message"
        self.assertIsNotNone(oracle.first_valid_record(valid))
        self.assertEqual(graph.normalize(valid), oracle.first_valid_record(valid))
        print("V09_CORPUS " + json.dumps(observations, sort_keys=True), flush=True)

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
