"""Same-process controls; experimental outcomes, not production gates."""
import json
import tracemalloc
from time import perf_counter_ns

import pcre2
from experiment_native import NativeRegions
from experiment_whole import WholeRuleDispatch, literal_prefix
from compare_alternative import observed, graph_run
from grok_rule_compiler import GrokRuleCompiler
from motif_graph_builder import build_motif_graph
from reference_normalizer import CompleteRule
from research_execution import timings
from rule_loader import RuleLoader
from search_budget import SearchBudget
from test_canonical_grammar import DATA, record_key
from test_motif_graph_builder import classify
from test_production_family import family_cases
from test_zeek_family import ENTRYPOINTS as FAMILY
from test_zeek_motif_pilot import ROOT
from test_integrated_normalization import ENTRYPOINTS as MIXED, cases as mixed_cases


def emit(kind, data):
    print("NEXT_" + kind + " " + json.dumps(data, sort_keys=True), flush=True)


def prepare(factory):
    start = perf_counter_ns()
    obj = factory()
    elapsed = (perf_counter_ns() - start) / 1e6
    tracemalloc.start()
    try:
        duplicate = factory()
        _, peak = tracemalloc.get_traced_memory()
        del duplicate
    finally:
        tracemalloc.stop()
    return obj, {"ms": elapsed, "python_peak_bytes": peak}


def compare(label, base, rules, names, subjects, overrides=None, priorities=None, stress=False):
    names = tuple(names)
    graph_pair, graph_cost = prepare(lambda: build_motif_graph(base, rules, names, overrides=overrides))
    graph, registry = graph_pair
    compiled = [GrokRuleCompiler(base, rules).compile_rule(n, jit=False) for n in names]
    prefixes = {c.name: literal_prefix((base | rules)[c.name], c.source) for c in compiled}
    refs = {c.name: CompleteRule(c.source, c.captures, jit=False) for c in compiled}
    runs = {"graph": graph_run(graph)}
    costs = {"graph": graph_cost}
    unavailable = {}
    for suffix, flags, jit in (("noopt", pcre2.NOOPT, False), ("default", 0, False), ("jit", 0, True)):
        for kind in ("native", "whole"):
            key = kind + "_" + suffix
            try:
                obj, cost = prepare(lambda: NativeRegions(base, rules, graph, flags, jit)
                                    if kind == "native" else WholeRuleDispatch(compiled, prefixes, flags, jit))
            except (pcre2.LibraryError, pcre2.PatternError, ValueError) as exc:
                unavailable[key] = str(exc)
                continue
            runs[key] = obj.run
            costs[key] = cost | {"metadata": obj.metadata}
    if priorities:
        obj, cost = prepare(lambda: WholeRuleDispatch(compiled, prefixes, 0, True, priorities))
        runs["explicit"] = obj.run
        costs["explicit"] = cost
    rows = []
    common = []
    for subject in subjects:
        outcomes = {k: observed(run, subject) for k, run in runs.items()}
        eligible = {}
        if not stress:
            for n, ref in refs.items():
                record = ref.first_valid_record(subject)
                if record is not None:
                    eligible[n] = (n, record)
        local = outcomes["graph"][:2]
        expected = {}
        for k in runs:
            if k.startswith("native") or k == "graph":
                expected[k] = local
            elif not stress:
                order = sorted(eligible, key=lambda n: (-(priorities or {}).get(n, 0) if k == "explicit" else 0, n))
                expected[k] = (eligible[order[0]] if order else None, None)
        errors = [k for k, e in expected.items() if record_key(outcomes[k][:2]) != record_key(e)]
        rows.append({"subject": subject, "eligible": sorted(eligible), "outcomes": outcomes, "policy_differences": errors})
        if not errors and all(record_key(v[:2]) == record_key(local) for v in outcomes.values()) and local[1] is None:
            common.append(subject)
    measurements = {}
    if common and not stress:
        values = timings({k: lambda run=run: [run(s, SearchBudget()) for s in common]
                          for k, run in runs.items()}, count=3, rounds=5)
        measurements = {k: v["median_us"]/len(common) for k, v in values.items()}
    if stress:
        for k, run in runs.items():
            value, error, _ = observed(run, "a;b;c;d;END")
            if error or value != ("R", {"f0":"a","f1":"b","f2":"c","f3":"d"}):
                raise AssertionError(("recovery", k, value, error))
    emit("COMPARISON", {"label": label, "costs": costs, "unavailable": unavailable,
                        "rows": rows, "common": len(common), "median_us": measurements})


def main():
    loader = RuleLoader(str(ROOT / "patterns"), False)
    base, rules = loader.load()
    compare("family", base, rules, FAMILY, [s for _, _, s in family_cases()],
            priorities={"BRO_HTTP": 1})
    compare("mixed", base, rules, MIXED, [s for _, s, _ in mixed_cases()])
    for group in DATA["groups"]:
        definitions = DATA["common_definitions"] | group["definitions"] | group["rules"]
        b, c = classify(definitions)
        compare(group["id"], b, c, group["rules"], [x["subject"] for x in group["cases"]],
                overrides=group.get("priority_preferences"),
                priorities={"B_BRANCH": 1} if "B_BRANCH" in group["rules"] else None)
    for count in (8, 32, 128):
        b = {"WORD": "[a-z]+", "INT": "[0-9]+"}
        c = {f"R{i:04d}": f"%{{WORD:word}} type(?:{i:04d}|common) %{{INT:n:int}}" for i in range(count)}
        compare(f"dynamic_{count}", b, c, c,
                ["abc type0000 42", f"abc type{count-1:04d} 42", "abc typecommon 42", "abc type9999 42"])
    b = {"DATA": ".*?"}
    c = {"R": ";".join(f"%{{DATA:f{i}}}" for i in range(4)) + ";END"}
    compare("stress", b, c, c, [";".join(["x"]*n) for n in (4,8,16,40,80)], stress=True)


if __name__ == "__main__":
    main()
