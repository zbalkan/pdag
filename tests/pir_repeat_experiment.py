"""R03.4: collapse equivalent capture-free repetition continuations.

Separate experimental control; never changes the reference evaluator.
Only positive-width, capture-free children qualify. Exact repetition count
is part of finite-bound state; for unbounded repeats counts >= minimum
are equivalent. A completed state has already emitted every candidate in
its original order, so revisiting it can only repeat earlier endpoints.
"""
from itertools import product
import json
from pathlib import Path
from unittest.mock import patch

import pir_ir
from pir_ir import Budget, Lowerer, has_capture, minimum_width
from pir_registry import InterningLowerer
from pir_inventory import load
from pir_compiled import compile_rules
from pir_resource_profile import profile
from test_production_family import family_cases

ROOT = Path(__file__).resolve().parents[1]
REFERENCE_REPEAT = pir_ir.repeated
MAX_STATES = 4096


def collapsed_repeat(op, text, start, budget):
    lo, hi, lazy = op.value
    child = op.children[0]
    if has_capture(child) or minimum_width(child) == 0:
        yield from REFERENCE_REPEAT(op,text,start,budget)
        return

    def state(count, offset):
        return (count if hi is not None else min(count,lo), offset)

    def remaining(count,offset):
        return iter(()) if hi is not None and count >= hi else iter(
            pir_ir._candidates(child,text,offset,budget))

    completed = set()
    stack = [(0,start,remaining(0,start),False)]
    while stack:
        count,offset,rest,entered = stack[-1]
        if not entered:
            budget.tick()
            stack[-1] = (count,offset,rest,True)
            if lazy and count >= lo:
                yield offset,()
        step = next(rest,None)
        if step is not None:
            end,raw = step
            if raw or end <= offset:
                raise AssertionError("Invalid certified repetition child")
            budget.tick()  # charge the state lookup, even on a hit
            if state(count+1,end) not in completed:
                stack.append((count+1,end,remaining(count+1,end),False))
            continue
        if not lazy and count >= lo:
            budget.tick()
            yield offset,()
        # Never publish a partly explored state or a resource failure.
        if len(completed) < MAX_STATES:
            completed.add(state(count,offset))
        stack.pop()


def distinct(stream):
    return list(dict.fromkeys(stream))


def outcomes(definitions, rule, text):
    root = InterningLowerer(definitions).rule(rule)
    graph = compile_rules(definitions,(rule,))
    runners = {"ir":lambda t,b: pir_ir.fullmatch(root,t,b),
               "graph":lambda t,b: graph.normalize(t,budget=b)}
    result = {}
    for name, run in runners.items():
        before = profile(run,text)
        with patch.object(pir_ir,"repeated",collapsed_repeat):
            after = profile(run,text)
        if before["status"] != "resource" and after["status"] != "resource":
            if before["result"] != after["result"]:
                raise AssertionError((rule,name,before,after))
        result[name] = {"baseline":before,"collapsed":after}
    return result


def main():
    definitions,_ = load(ROOT/"patterns")
    fixture = json.loads((ROOT/"tests/fixtures/pir_resource_cases.json").read_text())
    cases = [(c["rule"],bytes.fromhex(c["subject_hex"])) for c in fixture["synthetic_cases"]]
    family = family_cases()[45]
    if family[:2] != ("BRO_HTTP","synthetic-http"):
        raise AssertionError("Family fixture identity changed")
    cases.append(("ZEEK_HTTP",family[2].encode("ascii")))
    rows = [{"rule":name,"subject_hex":text.hex(),"variants":outcomes(definitions,name,text)}
            for name,text in cases]
    scaling = [{"length":n,"variants":outcomes({"R":"(?:a|aa)+b"},"R",b"a"*n+b"!")}
               for n in (4,8,12,16,20,32,64,128)]
    print("PIR_REPEAT_EXPERIMENT "+json.dumps({"cases":rows,"scaling":scaling},
                                             sort_keys=True),flush=True)


if __name__ == "__main__":
    main()
