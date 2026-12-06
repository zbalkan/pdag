"""E14–E18: compare ordered native batches with independent whole rules."""
import json
from time import perf_counter_ns

import pcre2
from compare_alternative import observed
from experiment_native import Endpoint, Region
from experiment_ordered import OrderedBatches
from experiment_whole import WholeRuleDispatch, literal_prefix
from grok_rule_compiler import GrokRuleCompiler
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
    print("ORDERED_" + kind + " " + json.dumps(data, sort_keys=True), flush=True)


def frontier():
    rows = []
    for label, flags, jit, directives in (
        ("noopt", pcre2.NOOPT, False, ""),
        ("default", 0, False, ""),
        ("jit", 0, True, ""),
        ("no_auto_possess", 0, False, "(*NO_AUTO_POSSESS)"),
        ("no_auto_possess_jit", 0, True, "(*NO_AUTO_POSSESS)"),
    ):
        for subject, offset in (("aaaEND", 0), ("é🙂aaaEND", 2)):
            region = Region(r"a+(?C'0')", (Endpoint(None, 1, ()),),
                            flags, jit, directives=directives)
            seen = []
            def resume(endpoint, end, raw):
                seen.append(end - offset)
                return "accepted" if end == offset + 1 else None
            result = region.visit(subject, offset, SearchBudget(), resume)
            rows.append({"mode": label, "offset": offset, "endpoints": seen, "result": result})
            if label == "noopt" and (seen != [3, 2, 1] or result != "accepted"):
                raise AssertionError(("frontier control", rows[-1]))
    emit("FRONTIER", rows)
    naive = Region(r"a+(?:aa\z(?C'0')|a\z(?C'1'))",
                   (Endpoint("FIRST", None, ()), Endpoint("SECOND", None, ())),
                   pcre2.NOOPT, False)
    winner = naive.visit("aaa", 0, SearchBudget(), lambda endpoint, end, raw: endpoint.rule)
    if winner != "SECOND":
        raise AssertionError(("naive factoring counterexample", winner))
    emit("NAIVE", {"subject": "aaa", "rule_first": "FIRST", "factored": winner})


def whole(base, rules, names, priorities, flags, jit):
    compiler = GrokRuleCompiler(base, rules)
    compiled = [compiler.compile_rule(n, jit=False) for n in names]
    prefixes = {c.name: literal_prefix((base | rules)[c.name], c.source) for c in compiled}
    return WholeRuleDispatch(compiled, prefixes, flags, jit, priorities)


def compare(label, base, rules, names, subjects, priorities=None, stress=False):
    names = tuple(names)
    priorities = priorities or {}
    runs, metadata, unavailable = {}, {}, {}
    for suffix, flags, jit in (("noopt", pcre2.NOOPT, False), ("default", 0, False), ("jit", 0, True)):
        for kind in ("whole", "batch", "factor"):
            key = kind + "_" + suffix
            start = perf_counter_ns()
            try:
                obj = (whole(base, rules, names, priorities, flags, jit) if kind == "whole"
                       else OrderedBatches(base, rules, names, priorities, factor=kind == "factor",
                                           flags=flags, jit=jit))
            except (pcre2.PatternError, pcre2.LibraryError) as exc:
                unavailable[key] = {"error": str(exc), "code": exc.code}
                continue
            metadata[key] = obj.metadata | {"startup_ms": (perf_counter_ns() - start) / 1e6}
            runs[key] = obj.run
    if "whole_noopt" not in runs:
        raise AssertionError("Missing interpreted whole-rule control")
    refs = {}
    if not stress:
        compiler = GrokRuleCompiler(base, rules)
        for n in names:
            c = compiler.compile_rule(n, jit=False)
            refs[n] = CompleteRule(c.source, c.captures, jit=False)
    rows, common = [], []
    for subject in subjects:
        outcomes = {k: observed(run, subject) for k, run in runs.items()}
        expected = None
        if not stress:
            for n in sorted(names, key=lambda n: (-priorities.get(n, 0), n)):
                record = refs[n].first_valid_record(subject)
                if record is not None:
                    expected = (n, record)
                    break
        differences = ([] if stress else
                       [k for k, v in outcomes.items() if record_key(v[:2]) != record_key((expected, None))])
        if not stress and not differences:
            common.append(subject)
        rows.append({"subject": subject, "expected": expected, "outcomes": outcomes,
                     "differences": differences})
    medians = {}
    if common:
        measured = timings({k: lambda run=run: [run(s, SearchBudget()) for s in common]
                            for k, run in runs.items()}, count=3, rounds=5)
        medians = {k: v["median_us"]/len(common) for k, v in measured.items()}
    if stress:
        for k, run in runs.items():
            value, error, _ = observed(run, "a;a;a;a;END;42")
            if error or value != ("R", {"x":"a", "n":42}):
                raise AssertionError(("recovery", k, value, error))
    emit("COMPARISON", {"label": label, "metadata": metadata, "unavailable": unavailable,
                        "rows": rows, "common": len(common), "median_us": medians})


def main():
    frontier()
    loader = RuleLoader(str(ROOT / "patterns"), False)
    base, rules = loader.load()
    compare("family", base, rules, FAMILY, [s for _, _, s in family_cases()], {"BRO_HTTP": 1})
    compare("mixed", base, rules, MIXED, [s for _, s, _ in mixed_cases()])
    for group in DATA["groups"]:
        b, c = classify(DATA["common_definitions"] | group["definitions"] | group["rules"])
        compare(group["id"], b, c, group["rules"], [x["subject"] for x in group["cases"]],
                {"B_BRANCH": 1} if "B_BRANCH" in group["rules"] else None)
    # Naive factoring changes rule-first precedence: greedy a+ would try
    # the lower-priority B suffix at endpoint 2 before A at endpoint 1.
    compare("unsafe_prefix", {"A": "a+"}, {"FIRST": "%{A:x}aa", "SECOND": "%{A:x}a"},
            ("FIRST", "SECOND"), ["aaa", "aa", "aaaa", "b"])
    # A unique delimiter endpoint permits factoring; explicit order may
    # differ from canonical order, including across noncontiguous groups.
    compare("priority_prefix", {"W": "[a-z]+"},
            {"A": "%{W:x} common", "B": "%{W:y} common", "C": "%{W:x} common"},
            ("A", "B", "C"), ["abc common", "abc bad"], {"C": 2, "B": 1})
    compare("quantified_separator", {"W": "[a-z]+"},
            {"A": "%{W:x} +a", "B": "%{W:x} +b"},
            ("A", "B"), ["abc a", "abc   b", "abca", "abc b"])
    for count in (8, 32, 128, 256, 512, 1024):
        b = {"WORD": "[a-z]+", "INT": "[0-9]+"}
        c = {f"R{i:04d}": f"%{{WORD:word}} type(?:{i:04d}|common) %{{INT:n:int}}" for i in range(count)}
        compare(f"dynamic_{count}", b, c, c,
                ["abc type0000 42", f"abc type{count-1:04d} 42", "abc typecommon 42", "abc type9999 42"],
                {f"R{count-1:04d}": 1})
    b = {"DATA": ".*?", "INT": "[0-9]+"}
    c = {"R": ";".join("%{DATA:x}" for _ in range(4)) + ";END;%{INT:n:int}"}
    compare("deep_stress", b, c, c,
            [";".join(f"x{i}" for i in range(n)) + ";END;42" for n in (4,8,16,40,80)],
            stress=True)


if __name__ == "__main__":
    main()
