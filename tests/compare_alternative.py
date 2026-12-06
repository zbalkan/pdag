"""Experimental comparison, not a production replacement.

Both branches run this identical workload. Ordinary results are compared
against a per-rule complete-expression oracle and the qualified local policy.
Resource outcomes are intentionally separate; all timing is diagnostic.
"""
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import json
from time import perf_counter_ns

from experiment_backend import build_modes, POLICY
from motif_graph_builder import build_motif_graph
from qualify_performance import compile_selected, sequential
from reference_normalizer import CompleteRule
from research_execution import timings
from rule_loader import RuleLoader
from search_budget import NormalizationResourceError, SearchBudget
from test_canonical_grammar import DATA, independent_rule, record_key
from test_integrated_normalization import ENTRYPOINTS as CORPUS, cases as corpus_cases
from test_motif_graph_builder import classify
from test_production_family import family_cases
from test_zeek_family import ENTRYPOINTS as FAMILY
from test_zeek_motif_pilot import ROOT


def report(kind, row):
    print("ALTERNATIVE_" + kind + " " + json.dumps(row, sort_keys=True), flush=True)


def observed(run, subject, budget=None):
    budget = budget if budget is not None else SearchBudget()
    try:
        result, error = run(subject, budget), None
    except NormalizationResourceError as exc:
        result, error = None, str(exc)
    if budget.depth:
        raise AssertionError("Continuation depth did not unwind")
    return result, error, {"calls": budget.calls, "events": budget.events,
                           "peak_depth": budget.peak_depth,
                           "resource_errors": int(error is not None)}


def graph_run(graph):
    return lambda subject, budget: graph.normalize_with_rule(subject, budget=budget)


def dataset(label, base, complex_, names, cases, *, overrides=None,
            independent=None, golden=False):
    names = tuple(names)
    start = perf_counter_ns()
    graph, registry = build_motif_graph(base, complex_, names, overrides=overrides)
    baseline_ms = (perf_counter_ns() - start) / 1e6
    refs = independent or {
        n: CompleteRule(registry.entries[n].compiled.source,
                        registry.entries[n].compiled.captures, jit=False)
        for n in names
    }
    start = perf_counter_ns()
    modes, metadata = build_modes(base, complex_, names, graph)
    backend_ms = (perf_counter_ns() - start) / 1e6
    whole, _ = sequential(compile_selected(base, complex_, names))
    controls = {"graph": graph_run(graph), "whole_noopt": whole}
    all_modes = controls | modes
    diffs = {m: [] for m in all_modes}
    invalid = {m: [] for m in all_modes}
    work = {m: Counter() for m in all_modes}
    cohorts = {m: {"unique": [], "ambiguous": [], "reject": []} for m in modes}
    rows = []
    for case, subject, authored in cases:
        eligible = {n: (n, record) for n, ref in refs.items()
                    if (record := ref.first_valid_record(subject)) is not None}
        local, err, _ = observed(controls["graph"], subject)
        if err or (local is None) != (not eligible):
            raise AssertionError(("reference", label, case, err, local))
        if local is not None and record_key(local) != record_key(eligible[local[0]]):
            raise AssertionError(("reference extraction", label, case, local))
        if golden and record_key(local) != record_key(authored):
            raise AssertionError(("authored golden", label, case, local, authored))
        canonical = eligible[min(eligible)] if eligible else None
        target = local if POLICY == "local" else canonical
        category = "ambiguous" if len(eligible) > 1 else "unique" if eligible else "reject"
        observations = {}
        for mode, run in all_modes.items():
            value, error, counts = observed(run, subject)
            depth = max(work[mode]["peak_depth"], counts.pop("peak_depth"))
            work[mode].update(counts)
            work[mode]["peak_depth"] = depth
            key = record_key(value)
            observations[mode] = (key, error)
            expected = local if mode == "graph" else canonical if mode == "whole_noopt" else target
            if error or key != record_key(expected):
                invalid[mode].append({"case": case, "expected": expected,
                                      "actual": value, "error": error})
            if error or key != record_key(local):
                diffs[mode].append({"case": case, "eligible": sorted(eligible),
                                    "local": local, "actual": value, "error": error})
        for mode in modes:
            if all(observations[m] == (record_key(local), None)
                   for m in ("graph", "whole_noopt", mode)):
                cohorts[mode][category].append(subject)
        rows.append((subject, target))
    measurements = {}
    for mode, categories in cohorts.items():
        measurements[mode] = {}
        for category, subjects in categories.items():
            if not subjects:
                continue
            funcs = {
                m: lambda run=all_modes[m]: [run(s, SearchBudget()) for s in subjects]
                for m in ("graph", "whole_noopt", mode)
            }
            values = timings(funcs, count=3, rounds=5)
            measurements[mode][category] = {
                "subjects": len(subjects),
                "median_us_per_subject": {m: v["median_us"] / len(subjects)
                                          for m, v in values.items()},
                "batch_samples_us": {m: v["samples_us"] for m, v in values.items()}
            }
    # Reentrant shared objects must not cross-contaminate results even for
    # a backend whose policy differs from the original graph.
    concurrent = {}
    for mode, run in modes.items():
        subjects = [s for s, _ in rows] * 2
        expected = [observed(run, s)[:2] for s in subjects]
        with ThreadPoolExecutor(max_workers=4) as pool:
            actual = list(pool.map(lambda s: observed(run, s)[:2], subjects))
        if record_key(actual) != record_key(expected):
            raise AssertionError(("concurrent divergence", label, mode))
        concurrent[mode] = len(subjects)
    report("DATASET", {"dataset": label, "policy": POLICY, "subjects": len(cases),
                       "reference_build_ms": baseline_ms,
                       "candidate_build_ms_including_all_modes": backend_ms,
                       "metadata": metadata, "work": {m: dict(w) for m, w in work.items()},
                       "policy_errors": invalid, "local_differences": diffs,
                       "concurrent_subjects": concurrent, "timings": measurements})


def resources():
    """Different extraction timing is a proposed contract, not equivalence."""
    base = {"INT": "[0-9]+", "DATA": ".*?"}
    rules = {"R": "%{INT:n:int}!END"}
    graph, _ = build_motif_graph(base, rules, rules)
    modes, metadata = build_modes(base, rules, tuple(rules), graph)
    runs = {"graph": graph_run(graph)} | modes
    rows = []
    for case, subject, limit in (
        ("oversized_rejected_syntax", "1" * 641 + "!BAD", None),
        ("oversized_complete", "1" * 641 + "!END", None),
        ("valid", "42!END", None),
        ("call_exhaustion", "42!END", 0),
    ):
        row = {"case": case}
        for mode, run in runs.items():
            value, err, counts = observed(run, subject,
                                          SearchBudget(max_calls=limit) if limit is not None else None)
            row[mode] = {"value": value, "error": err, **counts}
            if case in ("oversized_complete", "call_exhaustion") and err is None:
                raise AssertionError(("resource error suppressed", mode, case))
            if case == "valid" and (err or value != ("R", {"n": 42})):
                raise AssertionError(("valid resource recovery", mode))
            if mode != "graph" and case == "oversized_rejected_syntax" and (err or value is not None):
                raise AssertionError(("deferred extraction", mode, row))
            if observed(run, "42!END")[:2] != (("R", {"n": 42}), None):
                raise AssertionError(("resource recovery", mode))
        rows.append(row)
    report("RESOURCES", {"metadata": metadata, "cases": rows})


def scaling():
    """Direct literal discrimination, fixed typed field, no ambiguity.

    The native-region branch uses a direct ordered literal trie, avoiding
    O(n^2) registry proof cost in this runtime-only synthetic control.
    Both candidates receive identical rules and input.
    """
    from normalization_graph import Edge, GraphBuilder, literal_matcher
    from continuation_matcher import ContinuationMatcher
    from regex_transition import Capture
    for count in (1, 8, 32, 128, 512):
        base = {"INT": "[0-9]+"}
        rules = {f"R{i:04d}": f"event source service type{i:04d} %{{INT:n:int}}"
                 for i in range(count)}
        builder = GraphBuilder()
        prefixes = {}
        matcher = ContinuationMatcher(r"(?<n>[0-9]+)", (Capture("n", ("n",), "int"),))
        for name, raw in rules.items():
            node = 0
            for char in raw.removesuffix("%{INT:n:int}"):
                k = node, char
                if k not in prefixes:
                    target = builder.add_node()
                    prefixes[k] = target
                    builder.add_edge(node, Edge(target, 2, ("literal", char), literal_matcher(char)))
                node = prefixes[k]
            target = builder.add_node(rule=name)
            builder.add_edge(node, Edge(target, 1, ("motif", "%{INT:n:int}"), matcher))
        graph = builder.freeze()
        start = perf_counter_ns()
        modes, metadata = build_modes(base, rules, tuple(rules), graph)
        prepare_ms = (perf_counter_ns() - start) / 1e6
        whole, _ = sequential(compile_selected(base, rules, rules))
        runs = {"graph": graph_run(graph), "whole_noopt": whole} | modes
        cases = [(raw.replace("%{INT:n:int}", "42"), (name, {"n": 42}))
                 for i, (name, raw) in enumerate(rules.items()) if i in {0, count//2, count-1}]
        cases += [("not a format", None), (next(iter(rules.values())).replace("%{INT:n:int}", "bad"), None)]
        work = {}
        measurements = {}
        differences = {}
        for mode, run in runs.items():
            counts = Counter()
            differences[mode] = []
            for subject, expected in cases:
                actual, error, w = observed(run, subject)
                depth = max(counts["peak_depth"], w.pop("peak_depth"))
                counts.update(w)
                counts["peak_depth"] = depth
                if error or record_key(actual) != record_key(expected):
                    differences[mode].append({"subject": subject, "expected": expected,
                                              "actual": actual, "error": error})
            work[mode] = dict(counts)
        qualified = {m: run for m, run in runs.items() if not differences[m]}
        for category, selected in (
            ("success", [s for s, e in cases if e is not None]),
            ("reject", [s for s, e in cases if e is None]),
        ):
            values = timings({m: lambda run=run: [run(s, SearchBudget()) for s in selected]
                              for m, run in qualified.items()}, count=5)
            measurements[category] = {
                "subjects": len(selected),
                "median_us_per_subject": {m: v["median_us"]/len(selected)
                                          for m, v in values.items()},
                "batch_samples_us": {m: v["samples_us"] for m, v in values.items()}
            }
        report("SCALE", {"rules": count, "metadata": metadata, "prepare_ms": prepare_ms,
                         "work": work, "differences": differences, "timings": measurements})


def main():
    for group in DATA["groups"]:
        definitions = DATA["common_definitions"] | group["definitions"] | group["rules"]
        base, complex_ = classify(definitions)
        cases = [(c["id"], c["subject"],
                  (c["expected_rule"], c["expected_record"]) if c["expected_rule"] is not None else None)
                 for c in group["cases"]]
        refs = {n: independent_rule(definitions, n) for n in group["rules"]}
        dataset(group["id"], base, complex_, group["rules"], cases,
                overrides=group.get("priority_preferences"), independent=refs, golden=True)
    loader = RuleLoader(str(ROOT / "patterns"), False)
    base, complex_ = loader.load()
    if loader.errors:
        raise AssertionError(loader.errors)
    dataset("zeek_bro", base, complex_, FAMILY,
            [(str(i), s, None) for i, (_, _, s) in enumerate(family_cases())])
    dataset("apache_bind_syslog", base, complex_, CORPUS, corpus_cases(), golden=True)
    resources()
    scaling()


if __name__ == "__main__":
    main()
