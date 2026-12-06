"""C07 resource evidence; independent process high-water marks on Unix.

Counters are deterministic, timing and RSS diagnostic. RSS includes the
interpreter, compiled patterns, Python and native allocations, not just
PCRE2 matching heap. No wall-clock or total-process memory bound is implied.
"""
from dataclasses import replace
import json
import subprocess
import sys
import time
import tracemalloc
import unittest

from motif_graph_builder import build_motif_graph
from search_budget import DEFAULT_MAX_DEPTH, NormalizationResourceError, SearchBudget


def rss_peak_bytes():
    if sys.platform not in ("linux", "darwin"):
        return None
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def make_graph(depth):
    raw = ";".join(f"%{{UNIT:f{i}}}" for i in range(depth)) + ";END"
    graph, _ = build_motif_graph({"UNIT": "(?:a|b)+"}, {"R": raw}, ("R",))
    return graph


def observe(graph, subject, budget=None):
    budget = SearchBudget() if budget is None else budget
    start = time.perf_counter_ns()
    error = None
    try:
        record = graph.normalize_with_rule(subject, budget=budget)
    except NormalizationResourceError as exc:
        record = None
        error = str(exc)
    return {
        "outcome": "resource-error" if error else "no-match" if record is None else "match",
        "error": error, "record": record, "calls": budget.calls, "events": budget.events,
        "peak_depth": budget.peak_depth, "final_depth": budget.depth,
        "cache_entries": budget.failure_cache_entries, "cache_hits": budget.failure_cache_hits,
        "elapsed_ns": time.perf_counter_ns() - start,
    }


def profile_worker(depth):
    graph = make_graph(depth)
    field = "a" * 80
    prefix = ";".join([field] * depth)
    rows = []
    for label, subject in (("valid", prefix + ";END"), ("late-rejection", prefix + ";BAD"),
                           ("early-rejection", "x" + prefix[1:] + ";END")):
        before = rss_peak_bytes()
        row = observe(graph, subject)
        after = rss_peak_bytes()
        # Separate Python allocation instrumentation from the timing/RSS run.
        tracemalloc.start()
        try:
            measured = observe(graph, subject)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        row.pop("record")
        measured.pop("record")
        for key in ("outcome", "calls", "events", "peak_depth", "final_depth",
                    "cache_entries", "cache_hits"):
            if row[key] != measured[key]:
                raise AssertionError((label, key, row[key], measured[key]))
        rows.append(dict(row, case=label, length=len(subject), python_peak_bytes=peak,
                         rss_high_water_before=before, rss_high_water_after=after))
    return {"depth": depth, "cases": rows}


class AggregateResourceTests(unittest.TestCase):
    def test_depth_and_candidate_work_profiles(self):
        profiles = []
        for depth in (1, 8, 16, DEFAULT_MAX_DEPTH):
            # Fresh process per depth; high-water marks are process lifetime
            # measurements, not per-case native allocation deltas.
            output = subprocess.run([sys.executable, __file__, "--profile-worker", str(depth)],
                                    check=True, capture_output=True, text=True)
            profile = json.loads(output.stdout)
            self.assertEqual(profile["depth"], depth)
            valid, late, early = profile["cases"]
            self.assertEqual([r["outcome"] for r in (valid, late, early)],
                             ["match", "no-match", "no-match"])
            self.assertEqual(valid["peak_depth"], depth)
            self.assertEqual(late["peak_depth"], depth)
            self.assertEqual(early["peak_depth"], 1)
            self.assertGreater(late["events"], valid["events"])
            self.assertTrue(all(r["final_depth"] == 0 for r in profile["cases"]))
            self.assertTrue(all(r["calls"] <= SearchBudget().max_calls for r in profile["cases"]))
            profiles.append(profile)
            # Exact extraction and cached/uncached outcome at each depth.
            graph = make_graph(depth)
            subject = ";".join(["a" * 80] * depth) + ";END"
            target = ("R", {f"f{i}": "a" * 80 for i in range(depth)})
            self.assertEqual(graph.normalize_with_rule(subject), target)
            self.assertEqual(replace(graph, failure_reusable=frozenset()).normalize_with_rule(subject),
                             target)
        print("C07_AGGREGATE " + json.dumps(profiles, sort_keys=True), flush=True)

    def test_nested_native_limits_and_recovery(self):
        cases = (
            ("match", "ok|(?:a+)+b", "a" * 30, -47),
            ("depth", "ok|(?:a|b)+c", "a" * 1500 + "c", -53),
            ("heap", "ok|x" + "()" * 800 + "(?:a|b)+c", "x" + "a" * 100 + "c", -63),
        )
        evidence = []
        for depth in (1, 8, DEFAULT_MAX_DEPTH):
            for limit, source, tail, code in cases:
                with self.subTest(depth=depth, limit=limit):
                    raw = "%{PREFIX}" * (depth - 1) + "%{BOMB}"
                    graph, _ = build_motif_graph({"PREFIX": "x", "BOMB": source, "R": raw}, {}, ("R",))
                    prefix = "x" * (depth - 1)
                    budget = SearchBudget()
                    with self.assertRaisesRegex(NormalizationResourceError, f"Native PCRE2 {limit} limit") as exc:
                        graph.normalize_with_rule(prefix + tail, budget=budget)
                    self.assertEqual(exc.exception.__cause__.code, code)
                    self.assertEqual((budget.peak_depth, budget.depth), (depth, 0))
                    self.assertEqual((budget.calls, budget.events), (depth, depth - 1))
                    self.assertEqual(budget.failure_cache_entries, 0)
                    self.assertEqual(graph.normalize_with_rule(prefix + "ok"), ("R", {}))
                    self.assertIsNone(graph.normalize_with_rule(prefix + "z"))
                    evidence.append({"depth": depth, "limit": limit, "code": code,
                                     "calls": budget.calls, "events": budget.events})
        print("C07_NATIVE_LIMITS " + json.dumps(evidence, sort_keys=True), flush=True)

    def test_application_limits_at_depth_and_recovery(self):
        graph = make_graph(DEFAULT_MAX_DEPTH)
        subject = ";".join(["a"] * DEFAULT_MAX_DEPTH) + ";END"
        for budget, reason in ((SearchBudget(max_depth=8), "Continuation depth"),
                               (SearchBudget(max_calls=9), "Matcher call"),
                               (SearchBudget(max_events=9), "Candidate event")):
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(NormalizationResourceError, reason):
                    graph.normalize_with_rule(subject, budget=budget)
                self.assertEqual(budget.depth, 0)
                self.assertGreater(budget.peak_depth, 0)
                self.assertLessEqual(budget.peak_depth, budget.max_depth)
                self.assertEqual(budget.failure_cache_entries, 0)
                self.assertEqual(graph.normalize_with_rule(subject),
                                 ("R", {f"f{i}": "a" for i in range(DEFAULT_MAX_DEPTH)}))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--profile-worker":
        print(json.dumps(profile_worker(int(sys.argv[2]))))
    else:
        unittest.main()
