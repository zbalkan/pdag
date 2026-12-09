"""FD06: conservative literal compaction over a prepared outer PDAG.

Only singleton character predicates are eligible. No flattening across
captures, assertions, repetition, choices, or commitment. A compacted
edge retains its original sibling position. Internal nodes must be
nonaccepting, single-successor and singly referenced. The independent
uncompressed graph is retained. Specialization keys are not transferable.
"""
from collections import Counter
from dataclasses import replace
import gc
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns
import tracemalloc

from pir_ir import Budget, Op
from pir_candidate_graph import Edge, Node, matches
from pir_compiled import compile_rules, spans_to_record
from pir_inventory import load
from pir_sequence_experiment import failed_graph, failed_sequence
from search_budget import NormalizationResourceError
from test_production_family import family_cases
from unittest.mock import patch
import pir_ir

ROOT = Path(__file__).resolve().parents[1]


def singleton(op):
    return op.kind == "set" and len(op.value) == 1


def compact(nodes):
    incoming = Counter(e.target for n in nodes for e in n.edges)
    retained = {}
    pending = [0]
    literals = {}
    while pending:
        source = pending.pop()
        if source in retained:
            continue
        node = nodes[source]
        edges = []
        for edge in node.edges:
            target = edge.target
            motif = edge.motif
            if singleton(motif):
                chars = [next(iter(motif.value))]
                while (incoming[target] == 1 and not nodes[target].accepting
                       and len(nodes[target].edges) == 1):
                    following = nodes[target].edges[0]
                    if not singleton(following.motif):
                        break
                    chars.append(next(iter(following.motif.value)))
                    target = following.target
                if len(chars) > 1:
                    value = bytes(chars)
                    if value not in literals:
                        literals[value] = Op("literal_run",value)
                    motif = literals[value]
            edges.append(Edge(motif,target))
            pending.append(target)
        retained[source] = Node(tuple(edges),node.accepting)
    indices = {old:new for new,old in enumerate(sorted(retained))}
    return tuple(Node(tuple(Edge(e.motif,indices[e.target]) for e in retained[old].edges),
                      retained[old].accepting) for old in sorted(retained))


REFERENCE = pir_ir._candidates


def literal_candidates(op,text,start,budget):
    if op.kind != "literal_run":
        yield from REFERENCE(op,text,start,budget)
        return
    budget.tick()
    # Charge each inspected byte, not merely one startswith invocation.
    for i,c in enumerate(op.value):
        budget.tick()
        if start+i >= len(text) or text[start+i] != c:
            return
    yield start+len(op.value),()


def raw_stream(nodes,text,start=0,*,full=True,budget=None):
    with patch.object(pir_ir,"_candidates",literal_candidates):
        yield from matches(nodes,text,start,full=full,budget=budget)


def record_outcome(compiled,nodes,text,*,reuse=False):
    budget = Budget()
    def evaluator(op,text,start,budget):
        if op.kind == "literal_run":
            yield from literal_candidates(op,text,start,budget)
        elif reuse:
            yield from failed_sequence(op,text,start,budget)
        else:
            yield from REFERENCE(op,text,start,budget)
    walker = failed_graph if reuse else matches
    try:
        with patch.object(pir_ir,"_candidates",evaluator):
            result = None
            for name,_,raw in walker(nodes,text,budget=budget):
                record = spans_to_record(raw,text,compiled.bindings[name])
                if record is not None:
                    result = name,record
                    break
    except NormalizationResourceError as exc:
        return {"status":"resource","error":str(exc),"work":100000-budget.remaining}
    return {"status":"rejected" if result is None else "accepted",
            "result":result,"work":100000-budget.remaining}


def compare(definitions,names,subjects):
    variants = {}
    ordinary = {}
    for mode in ("original","compact","failure_reuse","compact_reuse"):
        gc.collect()
        tracemalloc.start()
        try:
            begin = perf_counter_ns()
            compiled = compile_rules(definitions,names)
            if mode.startswith("compact"):
                compiled = replace(compiled,nodes=compact(compiled.nodes),eligible=frozenset())
            elapsed = (perf_counter_ns()-begin)/1000
            retained,peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        reuse = mode.endswith("reuse")
        rows = [record_outcome(compiled,compiled.nodes,t,reuse=reuse) for t in subjects]
        samples = []
        for _ in range(5):
            begin = perf_counter_ns()
            for t in subjects:
                record_outcome(compiled,compiled.nodes,t,reuse=reuse)
            samples.append((perf_counter_ns()-begin)/1000/len(subjects))
        for i,row in enumerate(rows):
            if row["status"] != "resource":
                signature = row["status"],row["result"]
                if i in ordinary and ordinary[i] != signature:
                    raise AssertionError((mode,i,ordinary[i],signature))
                ordinary[i] = signature
        variants[mode] = {"nodes":len(compiled.nodes),
                          "edges":sum(len(n.edges) for n in compiled.nodes),
                          "retained_bytes":retained,"peak_bytes":peak,
                          "instrumented_build_us":elapsed,"median_us":median(samples),
                          "outcomes":rows}
        del compiled
    return variants


def main():
    rows = []
    for count in (1,8,32,128):
        definitions = {f"R{i:04}":f"prefix-common-{i:04}-suffix-%{{D:value}}" for i in range(count)}
        definitions["D"] = "[0-9]+"
        names = tuple(n for n in definitions if n!="D")
        subjects = tuple(f"prefix-common-{i:04}-suffix-42".encode("ascii")
                         for i in (0,count-1))+(b"prefix-common-9999-suffix-42",b"prefix-common-")
        rows.append({"rules":count,"variants":compare(definitions,names,subjects)})
    print("PIR_LITERAL_SYNTHETIC "+json.dumps(rows,sort_keys=True),flush=True)
    definitions,_ = load(ROOT/"patterns")
    names = ("BRO_CONN","BRO_DNS","BRO_FILES","BRO_HTTP",
             "ZEEK_CONN","ZEEK_DNS","ZEEK_FILES","ZEEK_HTTP")
    subjects = tuple(text.encode("ascii") for _,_,text in family_cases() if text.isascii())
    print("PIR_LITERAL_FAMILY "+json.dumps(compare(definitions,names,subjects),sort_keys=True),flush=True)


if __name__ == "__main__":
    main()
