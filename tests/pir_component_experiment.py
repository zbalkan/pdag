"""FD02: reusable executable component graphs, isolated feasibility control.

Compile capture-free sequence/choice descriptors into separate graph
components; use explicit, resumable calls. Keep capture-bearing, atomic,
lookaround and repetition boundaries intact. This is post-lowering
factoring, not a new source compiler. Never infer equivalence from labels.
"""
from dataclasses import dataclass
from itertools import product
from pathlib import Path
import json
import gc
import tracemalloc
from time import perf_counter_ns
from statistics import median

from pir_ir import Budget, candidates, has_capture
from pir_registry import InterningLowerer, structure
from pir_candidate_graph import Edge, Node
from search_budget import NormalizationResourceError

MAX_COMPONENT_DEPTH = 64


@dataclass(frozen=True, slots=True)
class Call:
    component: int


@dataclass(frozen=True, slots=True)
class Program:
    components: tuple
    root: int

    def candidates(self, text, start=0, budget=None):
        if not isinstance(text, bytes) or not text.isascii():
            raise ValueError("ASCII byte subject required")
        if not 0 <= start <= len(text):
            raise ValueError("Invalid offset")
        budget = Budget() if budget is None else budget
        try:
            yield from self._walk(self.root,text,start,budget,0)
        except RecursionError as exc:
            raise NormalizationResourceError("Component recursion limit") from exc

    def _walk(self, component, text, start, budget, depth):
        if depth >= MAX_COMPONENT_DEPTH:
            raise NormalizationResourceError("Component depth limit")
        nodes = self.components[component]

        def steps(node, offset):
            for edge in nodes[node].edges:
                budget.tick()
                if isinstance(edge.motif, Call):
                    stream = self._walk(edge.motif.component,text,offset,budget,depth+1)
                else:
                    stream = candidates(edge.motif,text,offset,budget)
                for end, raw in stream:
                    yield edge.target,end,raw

        raw = []
        stack = [(0,start,0,iter(steps(0,start)))]
        while stack:
            node,offset,checkpoint,remaining = stack[-1]
            step = next(remaining,None)
            if step is not None:
                target,end,inner = step
                before = len(raw)
                raw.extend(inner)
                stack.append((target,end,before,iter(steps(target,end))))
                continue
            if nodes[node].accepting:
                budget.tick()
                yield offset,tuple(raw)
            stack.pop()
            del raw[checkpoint:]


def compile_component(root, *, reuse=True, join=False):
    """Factor eligible composite occurrences; retain branch source order.

    Each component is a separate immutable acyclic graph. Use a single
    terminal for each path, with no merging of equal-valued sibling edges.
    A choice alternative that is a sequence remains one ordered call.
    Capture-bearing subtrees are opaque unless they are the root sequence.
    join=True permits only the explicit common exit of a capture-free choice.
    """
    components = []
    index = {}

    def build(op, depth=0):
        if depth >= MAX_COMPONENT_DEPTH:
            raise ValueError("Component construction depth limit")
        key = id(op)
        if reuse and key in index:
            return index[key]
        identifier = len(components)
        components.append(None)
        def motif(child):
            if child.kind in ("sequence","choice") and not has_capture(child):
                return Call(build(child,depth+1))
            return child
        if op.kind == "sequence":
            nodes = tuple(Node((Edge(motif(child),i+1),),())
                          for i,child in enumerate(op.children))
            nodes += (Node((),("accept",)),)
        elif op.kind == "choice" and not has_capture(op):
            # Each branch has its own terminal: no FD03 join in FD02.
            nodes = (Node(tuple(Edge(motif(child),1 if join else i+1)
                                for i,child in enumerate(op.children)),()),)
            nodes += tuple(Node((),("accept",)) for _ in range(1 if join else len(op.children)))
        else:
            nodes = (Node((Edge(op,1),),()),Node((),("accept",)))
        components[identifier] = nodes
        if reuse:
            index[key] = identifier
        return identifier
    identifier = build(root)
    return Program(tuple(components),identifier)


def first_full(stream, text):
    return next((tuple(sorted(raw)) for end,raw in stream if end==len(text)),None)


def measure(program):
    return {"components":len(program.components),
            "nodes":sum(map(len,program.components)),
            "edges":sum(len(n.edges) for c in program.components for n in c),
            "calls":sum(isinstance(e.motif,Call) for c in program.components
                        for n in c for e in n.edges)}


def experiment():
    # Descriptor interning is common to both component layouts. Isolate
    # executable graph sharing, not descriptor sharing or grammar changes.
    rows = []
    for count in (1,8,32,128):
        definitions = {"D":"(?:ab|ac)(?:xy|xz)","R":"%{D}"*count+"!"}
        root = InterningLowerer(definitions).rule("R")
        programs = {mode:compile_component(root,reuse=mode=="shared")
                    for mode in ("expanded","shared")}
        subjects = (b"abxy"*count+b"!",b"acxz"*count+b"?",b"abxy"*count)
        results = {}
        for mode,program in programs.items():
            samples, work = [], []
            for text in subjects:
                expected = first_full(candidates(root,text,0,Budget()),text)
                budget = Budget()
                actual = first_full(program.candidates(text,budget=budget),text)
                if expected != actual:
                    raise AssertionError((count,mode,text,expected,actual))
                work.append(100000-budget.remaining)
            for _ in range(5):
                start = perf_counter_ns()
                for text in subjects:
                    first_full(program.candidates(text),text)
                samples.append((perf_counter_ns()-start)/1000/len(subjects))
            results[mode] = {**measure(program),"work":work,"median_us":median(samples)}
        rows.append({"references":count,"variants":results})
    print("PIR_COMPONENT_EXPERIMENT "+json.dumps(rows,sort_keys=True),flush=True)


if __name__ == "__main__":
    experiment()
