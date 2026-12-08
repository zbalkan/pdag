"""R03: bounded diagnostic profiling, not an execution optimization.

The input corpus is pinned to actual previously observed exhaustion cases.
Count operation entries, repeated (descriptor, offset) visits and yields.
Instrumentation is invocation-local; do not time the instrumented evaluator.
"""
from collections import Counter
import json
from pathlib import Path
from unittest.mock import patch

import pir_ir
from pir_ir import Budget, Lowerer
from pir_registry import InterningLowerer
from pir_inventory import load
from pir_compiled import compile_rules
from search_budget import NormalizationResourceError
from test_production_family import family_cases

ROOT = Path(__file__).resolve().parents[1]


def profile(run, text):
    budget = Budget()
    initial = budget.remaining
    entries, yields, states = Counter(), Counter(), Counter()
    descriptors = {}
    original = pir_ir._candidates

    def observe(op, subject, offset, work):
        identity = id(op)
        descriptors[identity] = op
        entries[op.kind] += 1
        states[identity, offset] += 1
        for result in original(op, subject, offset, work):
            yields[op.kind] += 1
            yield result

    # The patch is confined to this single-threaded diagnostic harness.
    with patch.object(pir_ir, "_candidates", observe):
        try:
            result = run(text, budget)
        except NormalizationResourceError as exc:
            outcome = {"status": "resource", "error": str(exc)}
        else:
            outcome = {"status": "accepted" if result is not None else "rejected",
                       "result": result}
    by_kind = Counter()
    for (identity, _), count in states.items():
        by_kind[descriptors[identity].kind] += count - 1
    return {**outcome, "work": initial-budget.remaining,
            "entries": dict(entries), "yields": dict(yields),
            "unique_states": len(states),
            "repeated_entries": sum(by_kind.values()),
            "repeated_by_kind": dict(by_kind),
            "unique_descriptors": len(descriptors),
            "peak_visits_per_state": max(states.values(), default=0)}


def compare(definitions, rule, text):
    owned = Lowerer(definitions).rule(rule)
    shared = InterningLowerer(definitions).rule(rule)
    graph = compile_rules(definitions, (rule,))
    results = {
        "owned_ir": profile(lambda t,b: pir_ir.fullmatch(owned,t,b),text),
        "interned_ir": profile(lambda t,b: pir_ir.fullmatch(shared,t,b),text),
        "graph": profile(lambda t,b: graph.normalize(t,budget=b),text),
        "specialized_graph": profile(lambda t,b: graph.normalize(t,budget=b,specialize=True),text),
    }
    # Interning is a storage optimization: exact results and work remain.
    for field in ("status", "result", "error", "work", "entries", "yields"):
        if results["owned_ir"].get(field) != results["interned_ir"].get(field):
            raise AssertionError((rule,field,results))
    a,b = results["graph"],results["specialized_graph"]
    if a["status"] != "resource" and b["status"] != "resource":
        if a["result"] != b["result"]:
            raise AssertionError((rule,"specialization changed outcome",results))
    return results


def main():
    definitions,_ = load(ROOT/"patterns")
    fixture = json.loads((ROOT/"tests/fixtures/pir_resource_cases.json").read_text())
    rows = []
    for case in fixture["synthetic_cases"]:
        rule = case["rule"]
        text = bytes.fromhex(case["subject_hex"])
        rows.append({"rule": rule, "subject_hex": text.hex(),
                     "length": len(text), "variants": compare(definitions,rule,text)})
    family = family_cases()[45]
    if family[:2] != ("BRO_HTTP","synthetic-http"):
        raise AssertionError("Family fixture identity changed")
    text = family[2].encode("ascii")
    rows.append({"rule":"ZEEK_HTTP","case":"BRO_HTTP:45:synthetic-http",
                 "subject_hex":text.hex(),"length":len(text),
                 "variants":compare(definitions,"ZEEK_HTTP",text)})
    # A controlled ambiguous rejection family. No assumption that repeated
    # descriptor visits are memoizable continuation states.
    synthetic = {"R": "(?:a|aa)+b"}
    scaling = [{"length":n,"variants":compare(synthetic,"R",b"a"*n+b"!")}
               for n in (4,8,12,16,20)]
    print("PIR_RESOURCE_PROFILE "+json.dumps({"cases":rows,"scaling":scaling},
                                           sort_keys=True),flush=True)


if __name__ == "__main__":
    main()
