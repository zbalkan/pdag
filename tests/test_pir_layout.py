"""REG04: isolate descriptor storage from graph semantics.

Use the qualified Phase I deterministic primitives and identical compact
graph topology. This is a physical-layout control, not the Grok compiler.
Compare owned descriptors, direct shared references and ID-based lookups.
"""
from dataclasses import dataclass
import gc
import json
from statistics import median
from time import perf_counter_ns
import tracemalloc
from types import MappingProxyType
import unittest

from normalization_graph import materialize
from procedural_pdag import Motif, ProceduralPDAG, Work, endpoint, field, lit
from research_procedural import basic_rules, basic_cases
from search_budget import NormalizationResourceError

MODES = ("owned", "direct", "indexed", "dictionary")


@dataclass(frozen=True, slots=True)
class Layout:
    nodes: tuple
    accepting: tuple
    table: object
    descriptors: int

    def run(self, text, work=None):
        if not isinstance(text, bytes) or not text.isascii() or b"\0" in text:
            raise ValueError("ASCII bytes pilot subject required")
        work = Work() if work is None else work
        stack = [(0, 0, (), iter(self.nodes[0]))]
        while stack:
            work.peak_frames = max(work.peak_frames, len(stack))
            node, offset, assignments, remaining = stack[-1]
            step = next(remaining, None)
            if step is None:
                if self.accepting[node] and offset == len(text):
                    record = materialize(assignments)
                    if record is not None:
                        return self.accepting[node][0], record
                stack.pop()
                if stack:
                    work.backtracks += 1
                continue
            reference, binding, target = step
            motif = reference if self.table is None else self.table[reference]
            work.call()
            end = endpoint(motif, text, offset, work)
            if end is None:
                continue
            captures = ((binding, text[offset:end].decode("ascii")),) if binding else ()
            work.candidates += 1
            stack.append((target, end, assignments + captures, iter(self.nodes[target])))
        return None


def build(nodes, mode):
    if mode not in MODES:
        raise ValueError("Unknown representation")
    index = {}
    descriptors = []
    edges = []
    count = 0
    for node in nodes:
        outgoing = []
        for motif, target in node.edges:
            if motif.kind == "component":
                raise ValueError("Component execution is outside this layout control")
            key = (motif.kind, motif.arg)
            if mode == "owned":
                reference = Motif(*key)
                count += 1
            else:
                number = index.get(key)
                if number is None:
                    number = len(descriptors)
                    index[key] = number
                    descriptors.append(Motif(*key))
                reference = descriptors[number] if mode == "direct" else number
            outgoing.append((reference, motif.field, target))
        edges.append(tuple(outgoing))
    table = None
    if mode == "indexed":
        table = tuple(descriptors)
    elif mode == "dictionary":
        table = MappingProxyType(dict(enumerate(descriptors)))
    return Layout(tuple(edges), tuple(n.accepting for n in nodes), table,
                  count if mode == "owned" else len(descriptors))


def compare(graph, subjects, layouts):
    for subject in subjects:
        baseline_work = Work()
        expected = graph.run(subject, baseline_work)
        for name, layout in layouts.items():
            work = Work()
            actual = layout.run(subject, work)
            if actual != expected or work != baseline_work:
                raise AssertionError((name, subject, expected, actual, baseline_work, work))


class LayoutTests(unittest.TestCase):
    def test_goldens(self):
        graph = ProceduralPDAG(basic_rules())
        layouts = {mode: build(graph.root, mode) for mode in MODES}
        compare(graph, [subject for subject, _ in basic_cases()], layouts)
        for subject, expected in basic_cases():
            self.assertEqual(graph.run(subject), expected)
        self.assertLess(layouts["direct"].descriptors, layouts["owned"].descriptors)

    def test_independent_paths_and_terminals(self):
        rules = {"A": (lit("A"),), "AXC": (lit("A"), lit("X"), lit("C")),
                 "BXD": (lit("B"), lit("X"), lit("D")),
                 "AXY": (lit("A"), lit("X"), lit("Y")),
                 "BXY": (lit("B"), lit("X"), lit("Y"))}
        graph = ProceduralPDAG(rules, compact=False)
        layouts = {mode: build(graph.root, mode) for mode in MODES}
        cases = {b"A": ("A", {}), b"AXC": ("AXC", {}), b"BXD": ("BXD", {}),
                 b"AXY": ("AXY", {}), b"BXY": ("BXY", {}),
                 b"AXD": None, b"BXC": None, b"AX": None}
        compare(graph, cases, layouts)
        for subject, expected in cases.items():
            for layout in layouts.values():
                self.assertEqual(layout.run(subject), expected)

    def test_bindings_and_rollback(self):
        graph = ProceduralPDAG({
            "A": (field("number", "x"), lit(" "), field("number", "x")),
            "B": (field("word", "a"), lit(" "), field("word", "b")),
            "EMPTY": (lit("e"), field("rest", "tail")),
        })
        layouts = {mode: build(graph.root, mode) for mode in MODES}
        compare(graph, (b"12 12", b"12 13", b"e", b"12 ", b""), layouts)
        for layout in layouts.values():
            self.assertEqual(layout.run(b"12 13"), ("B", {"a":"12","b":"13"}))
            with self.assertRaises(NormalizationResourceError):
                layout.run(b"12 12", Work(max_calls=0))
            self.assertEqual(layout.run(b"12 12"), ("A", {"x":"12"}))


def cohorts():
    yield "basic", basic_rules(), tuple(s for s, _ in basic_cases())
    for count in (8, 128, 1024):
        for repeated in (True, False):
            rules = {}
            subjects = []
            for i in range(count):
                selector = f"{i:04d} "
                if repeated:
                    tail = (field("number", "a"), lit(":"),
                            field("number", "b"), lit(":"),
                            field("number", "c"), lit("!"))
                    suffix = "12:34:56!"
                else:
                    suffix = f"unique-{i:04d}-suffix!"
                    tail = (lit(suffix),)
                rules[f"R{i:04d}"] = (lit(selector),) + tail
                if i in (0, count//2, count-1):
                    subjects.extend(((selector+suffix).encode(),
                                     (selector+suffix[:-1]+"?").encode()))
            subjects.append(b"9999 missing")
            yield f"{count}-{'reuse' if repeated else 'literal'}", rules, tuple(subjects)


def allocations(nodes, mode):
    # The input graph and shared immutable payload strings/bytes pre-exist.
    # Measure incremental Python allocations for the layout, not whole RSS.
    gc.collect()
    tracemalloc.start()
    try:
        layout = build(nodes, mode)
        retained, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return retained, peak, layout.descriptors


def benchmark():
    for name, rules, subjects in cohorts():
        graph = ProceduralPDAG(rules)
        layouts = {mode: build(graph.root, mode) for mode in MODES}
        compare(graph, subjects, layouts)
        storage = {}
        for mode in MODES:
            retained, peak, descriptors = allocations(graph.root, mode)
            storage[mode] = {"retained_bytes":retained,"peak_bytes":peak,
                             "descriptors":descriptors}
        build_samples = {mode: [] for mode in MODES}
        run_samples = {mode: [] for mode in MODES}
        for round_ in range(7):
            order = MODES[round_%len(MODES):]+MODES[:round_%len(MODES)]
            for mode in order:
                start = perf_counter_ns()
                candidate = build(graph.root, mode)
                build_samples[mode].append((perf_counter_ns()-start)/1000)
                del candidate
                start = perf_counter_ns()
                for _ in range(20):
                    for subject in subjects:
                        layouts[mode].run(subject)
                run_samples[mode].append((perf_counter_ns()-start)/1000/(20*len(subjects)))
        print("PIR_LAYOUT "+json.dumps({
            "cohort":name,"rules":len(rules),"subjects":len(subjects),
            "nodes":graph.nodes,"edges":sum(len(n.edges) for n in graph.root),
            "storage":storage,
            "build_median_us":{m:median(v) for m,v in build_samples.items()},
            "run_median_us":{m:median(v) for m,v in run_samples.items()},
            "run_samples_us":run_samples},sort_keys=True),flush=True)


if __name__=="__main__":
    benchmark()
