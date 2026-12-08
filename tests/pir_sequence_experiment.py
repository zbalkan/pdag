"""R03.5: reuse syntactically failed sequence and graph continuations.

Only states that emitted no candidate at all may be cached. Incoming
captures cannot affect syntactic matching in the supported IR. A yielded
candidate may subsequently fail conversion or a caller continuation;
that is NOT a syntactic failure. Do not cache it. This isolated experiment
preserves the full ordered raw stream, unlike duplicate-state collapse.
"""
import json
from pathlib import Path
from unittest.mock import patch

import pcre2
import pir_ir
import pir_candidate_graph as graph
from pir_ir import Budget
from pir_registry import InterningLowerer
from pir_inventory import load
from pir_compiled import compile_rules
from pir_repeat_experiment import collapsed_repeat
from search_budget import NormalizationResourceError
from test_production_family import family_cases
from rule_loader import RuleLoader
from grok_rule_compiler import GrokRuleCompiler
from reference_normalizer import CompleteRule

ROOT = Path(__file__).resolve().parents[1]
MAX_STATES = 4096
REFERENCE = pir_ir._candidates


def failed_sequence(op, text, start, budget):
    if op.kind != "sequence":
        yield from REFERENCE(op,text,start,budget)
        return
    budget.tick()
    if not op.children:
        yield start,()
        return
    failed = set()
    joined = []
    # Each frame retains its original offset and whether its entire
    # suffix has produced any raw candidate, independently of captures.
    stack = [(0,start,0,iter(pir_ir._candidates(op.children[0],text,start,budget)),False)]
    while stack:
        index,offset,checkpoint,remaining,emitted = stack[-1]
        del joined[checkpoint:]
        step = next(remaining,None)
        if step is None:
            if not emitted and len(failed) < MAX_STATES:
                failed.add((index,offset))
            stack.pop()
            if emitted and stack:
                i,o,c,r,_ = stack[-1]
                stack[-1] = (i,o,c,r,True)
            continue
        end,raw = step
        joined.extend(raw)
        if index+1 == len(op.children):
            stack[-1] = (index,offset,checkpoint,remaining,True)
            yield end,tuple(joined)
        else:
            budget.tick()
            if (index+1,end) not in failed:
                stack.append((index+1,end,len(joined),
                              iter(pir_ir._candidates(op.children[index+1],text,end,budget)),False))


def failed_graph(nodes,text,start=0,*,full=True,budget=None,single_endpoint=frozenset()):
    if not isinstance(text,bytes) or not text.isascii():
        raise ValueError("ASCII byte subject required")
    if not 0 <= start <= len(text):
        raise ValueError("Invalid offset")
    budget = Budget() if budget is None else budget
    failed = set()
    raw = []
    stack = [(0,start,0,iter(graph.steps(nodes,0,text,start,budget,single_endpoint)),False)]
    while stack:
        node,offset,checkpoint,remaining,emitted = stack[-1]
        step = next(remaining,None)
        if step is not None:
            target,end,inner = step
            budget.tick()
            if (target,end) in failed:
                continue
            before = len(raw)
            raw.extend(inner)
            stack.append((target,end,before,iter(graph.steps(
                nodes,target,text,end,budget,single_endpoint)),False))
            continue
        if not full or offset == len(text):
            for name in nodes[node].accepting:
                budget.tick()
                emitted = True
                yield name,offset,tuple(sorted(raw))
        if not emitted and len(failed) < MAX_STATES:
            failed.add((node,offset))
        stack.pop()
        del raw[checkpoint:]
        if emitted and stack:
            n,o,c,r,_ = stack[-1]
            stack[-1] = (n,o,c,r,True)


def run_variant(compiled,text,variant):
    # Single-threaded experiment; the reference evaluator is restored.
    from contextlib import ExitStack
    import pir_compiled
    with ExitStack() as context:
        if variant in ("sequence","combined"):
            context.enter_context(patch.object(pir_ir,"_candidates",failed_sequence))
            context.enter_context(patch.object(pir_compiled,"matches",failed_graph))
        if variant == "combined":
            context.enter_context(patch.object(pir_ir,"repeated",collapsed_repeat))
        budget = Budget()
        try:
            record = compiled.normalize(text,budget=budget)
        except NormalizationResourceError as exc:
            return {"status":"resource","error":str(exc),"work":100000-budget.remaining}
        return {"status":"rejected" if record is None else "accepted",
                "record":record,"work":100000-budget.remaining}


def native_outcome(oracle, text):
    try:
        record = oracle.first_valid_record(text)
    except NormalizationResourceError as exc:
        return {"status": "resource", "error": str(exc)}
    except pcre2.LibraryError as exc:
        # Only known native resource limits are inconclusive. Unexpected
        # library errors must still fail qualification.
        if str(exc).lower() not in ("match limit exceeded", "depth limit exceeded",
                                    "heap limit exceeded", "jit stack limit reached"):
            raise
        return {"status": "resource", "error": str(exc)}
    return {"status": "rejected" if record is None else "accepted", "record": record}


def main():
    definitions,_ = load(ROOT/"patterns")
    loader = RuleLoader(str(ROOT/"patterns"),False)
    base,complex_ = loader.load()
    if loader.errors:
        raise AssertionError(loader.errors)
    compiler = GrokRuleCompiler(base,complex_)
    fixture = json.loads((ROOT/"tests/fixtures/pir_resource_cases.json").read_text())
    cases = [(c["rule"],bytes.fromhex(c["subject_hex"])) for c in fixture["synthetic_cases"]]
    family = family_cases()[45]
    if family[:2] != ("BRO_HTTP","synthetic-http"):
        raise AssertionError("Family fixture identity changed")
    cases.append(("ZEEK_HTTP",family[2].encode("ascii")))
    rows = []
    for name,text in cases:
        compiled = compile_rules(definitions,(name,))
        native = compiler.compile_rule(name,jit=False)
        oracle = CompleteRule(native.source,native.captures,jit=False)
        native_result = native_outcome(oracle,text.decode("ascii"))
        variants = {v:run_variant(compiled,text,v) for v in ("baseline","sequence","combined")}
        completed = {v:r["record"] for v,r in variants.items() if r["status"] != "resource"}
        if completed and any(r != next(iter(completed.values())) for r in completed.values()):
            raise AssertionError((name,text.hex(),completed))
        if native_result["status"] != "resource":
            expected = native_result["record"]
            target = None if expected is None else (name,expected)
            for v,record in completed.items():
                if record != target:
                    raise AssertionError((name,v,text.hex(),target,record))
        rows.append({"rule":name,"subject_hex":text.hex(),"native":native_result,
                     "native_compared":list(completed) if native_result["status"] != "resource" else [],
                     "variants":variants})
    print("PIR_SEQUENCE_EXPERIMENT "+json.dumps(rows,sort_keys=True),flush=True)


if __name__ == "__main__":
    main()
