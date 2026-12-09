"""FD03: explicit common alternative exits, with an interned IR control.

A capture-free ordered choice already has one logical continuation.
Joining only its accepting exits preserves edge order and multiplicity;
no prefix factoring, arbitrary node merging or cache is introduced.
Measure retained Python allocations including the common IR compiler.
"""
import gc
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns
import tracemalloc

from pir_ir import Budget, candidates
from pir_registry import InterningLowerer, structure
from pir_component_experiment import compile_component, first_full, measure
from pir_inventory import load, Unsupported
from pir_integrated_qualification import witness
from search_budget import NormalizationResourceError

ROOT = Path(__file__).resolve().parents[1]


def build(definitions, name, mode):
    root = InterningLowerer(definitions).rule(name)
    if mode == "ir":
        return root
    return compile_component(root, reuse=True, join=mode == "joined")


def stream(program, mode, text, budget):
    return (candidates(program,text,0,budget) if mode == "ir"
            else program.candidates(text,budget=budget))


def outcome(program, mode, text):
    budget = Budget()
    try:
        raw = first_full(stream(program,mode,text,budget),text)
    except NormalizationResourceError as exc:
        return {"status":"resource","error":str(exc),"work":100000-budget.remaining}
    return {"status":"rejected" if raw is None else "accepted",
            "raw":raw,"work":100000-budget.remaining}


def compare(definitions,name,subjects):
    modes = ("ir","separate","joined")
    results = {}
    ordinary = {}
    for mode in modes:
        gc.collect()
        tracemalloc.start()
        try:
            start = perf_counter_ns()
            program = build(definitions,name,mode)
            build_us = (perf_counter_ns()-start)/1000
            retained,peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        runs = [outcome(program,mode,text) for text in subjects]
        samples = []
        for _ in range(5):
            start = perf_counter_ns()
            for text in subjects:
                outcome(program,mode,text)
            samples.append((perf_counter_ns()-start)/1000/len(subjects))
        for i,row in enumerate(runs):
            if row["status"] != "resource":
                signature = row["status"],row["raw"]
                if i in ordinary and ordinary[i] != signature:
                    raise AssertionError((name,mode,i,ordinary[i],signature))
                ordinary[i] = signature
        layout = (dict(zip(("logical_ops","unique_ops"),structure(program)))
                  if mode == "ir" else measure(program))
        results[mode] = {**layout,"retained_bytes":retained,"peak_bytes":peak,
                         "instrumented_build_us":build_us,
                         "median_us":median(samples),"outcomes":runs}
        del program
    return results


def main():
    rows = []
    for count in (1,8,32,128):
        definitions = {"D":"(?:ab|ac)(?:xy|xz)","R":"%{D}"*count+"!"}
        subjects = (b"abxy"*count+b"!",b"acxz"*count+b"?",b"abxy"*count)
        rows.append({"references":count,"variants":compare(definitions,"R",subjects)})
    print("PIR_JOIN_SYNTHETIC "+json.dumps(rows,sort_keys=True),flush=True)
    definitions,_ = load(ROOT/"patterns")
    corpus = []
    for name in ("BRO_CONN","BRO_DNS","BRO_FILES","BRO_HTTP",
                 "ZEEK_CONN","ZEEK_DNS","ZEEK_FILES","ZEEK_HTTP"):
        root = InterningLowerer(definitions).rule(name)
        samples = {b"",b"!"}
        for variant in range(3):
            text = witness(root,variant)
            if text is not None:
                samples.update((text,text+b"!"))
        corpus.append({"rule":name,"subjects":len(samples),
                       "variants":compare(definitions,name,sorted(samples))})
    print("PIR_JOIN_CORPUS "+json.dumps(corpus,sort_keys=True),flush=True)


if __name__ == "__main__":
    main()
