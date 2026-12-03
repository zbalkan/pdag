"""M20: complete ZEEK_CONN and ZEEK_DNS motif-sharing experiment.

Explicitly scoped to two actual definitions. This is not a general Grok
decomposer, priority implementation, or production normalization engine.
All matching is interpreted; no nested JIT.
"""
from dataclasses import dataclass
import json
from pathlib import Path
import re
import statistics
import time
import unittest

from grok_rule_compiler import GrokRuleCompiler
from normalization_graph import materialize
from reference_normalizer import CompleteRule
from regex_transition import convert
from rule_loader import RuleLoader
from test_binding_continuation import Probe, Work

ROOT = Path(__file__).resolve().parents[1]
RULES = ("ZEEK_CONN", "ZEEK_DNS")
REF = re.compile(r"%\{[A-Za-z0-9_]+(?::[^}:]+){0,2}\}")


def record_key(record):
    # Distinguish int from float, and missing from empty.
    return json.dumps(record, sort_keys=True, ensure_ascii=False)


class Motif:
    def __init__(self, compiled, terminal=False):
        self.probe = Probe("(?:" + compiled.source + ")" + (r"\z" if terminal else ""))
        self.fields = tuple((self.probe.pattern.groupindex[c.group]-1, c)
                            for c in compiled.captures)

    def visit(self, subject, offset, work, continuation):
        def candidate(value):
            end, groups = value
            assignments = []
            for index, capture in self.fields:
                raw = groups[index]
                if raw is not None:
                    try:
                        converted = convert(raw, capture.conversion)
                    except ValueError:
                        return False
                    assignments.append((capture.path, converted))
            return continuation(end, tuple(assignments))
        return self.probe.invoke(subject, offset, work, candidate)


@dataclass(frozen=True)
class Edge:
    key: tuple[str, str]
    target: int


@dataclass(frozen=True)
class Node:
    accepting: str | None
    edges: tuple[Edge, ...]


class Pilot:
    def __init__(self):
        loader = RuleLoader(str(ROOT / "patterns"), False)
        base, complex_rules = loader.load()
        if loader.errors:
            raise AssertionError(loader.errors)
        definitions = base | complex_rules
        compiler = GrokRuleCompiler(base, complex_rules)
        self.oracle = {}
        self.paths = {}
        self.motifs = {}
        self.parts = {}
        for name in RULES:
            compiled = compiler.compile_rule(name, jit=False)
            self.oracle[name] = CompleteRule(compiled.source, compiled.captures, jit=False)
            # Scope-specific, fail-closed extraction of seven top-level
            # reference tokens followed by literal tabs. No general regex split.
            remaining = definitions[name]
            path = []
            for _ in range(7):
                token = REF.match(remaining)
                if token is None or not remaining.startswith(r"\t", token.end()):
                    raise AssertionError("Pilot prefix changed: " + name)
                key = ("motif", token[0])
                path.extend((key, ("literal", "\t")))
                remaining = remaining[token.end()+2:]
            # Suffix identity is distinct per rule; no inferred equivalence.
            key = ("suffix", name)
            path.append(key)
            self.parts[key] = remaining
            self.paths[name] = tuple(path)
        if self.paths[RULES[0]][:-1] != self.paths[RULES[1]][:-1]:
            raise AssertionError("Pilot shared prefix changed")
        for path in self.paths.values():
            for key in path:
                kind, value = key
                if kind == "literal" or key in self.motifs:
                    continue
                source = self.parts[key] if kind == "suffix" else value
                # Use the existing compiler for lexical expansion and capture
                # metadata. Oracle shares expansion, not graph or extraction.
                synthetic = "M20_PILOT_FRAGMENT"
                if synthetic in definitions:
                    raise AssertionError("Synthetic name collision")
                fragment = GrokRuleCompiler(base, complex_rules | {synthetic: source})
                self.motifs[key] = Motif(fragment.compile_rule(synthetic, jit=False),
                                         terminal=kind == "suffix")
        self.shared = self.build(RULES, share=True)
        self.independent = self.build(RULES, share=False)
        self.single = {name: self.build((name,), share=True) for name in RULES}

    def build(self, names, share):
        # Ordered adjacency is fixed at build time. Canonical rule name order
        # only; this pilot deliberately does not assess priority inference.
        edges = [[]]
        accepting = [None]
        for name in sorted(names):
            node = 0
            for key in self.paths[name]:
                existing = next((e.target for e in edges[node] if e.key == key), None) if share else None
                if existing is None:
                    existing = len(edges)
                    edges.append([])
                    accepting.append(None)
                    edges[node].append(Edge(key, existing))
                node = existing
            if accepting[node] is not None:
                raise AssertionError("Duplicate accepting node")
            accepting[node] = name
        return tuple(Node(a, tuple(e)) for a, e in zip(accepting, edges))

    def graph(self, nodes, subject):
        work = Work(max_events=100_000, max_depth=32)
        result = None
        literal_attempts = 0
        edge_attempts = 0

        def walk(node_id, offset, assignments):
            nonlocal result, literal_attempts, edge_attempts
            node = nodes[node_id]
            # Accepted A08: continuations before acceptance.
            for edge in node.edges:
                edge_attempts += 1
                kind, value = edge.key
                if kind == "literal":
                    literal_attempts += 1
                    if subject.startswith(value, offset):
                        if walk(edge.target, offset+len(value), assignments):
                            return True
                else:
                    if self.motifs[edge.key].visit(
                        subject, offset, work,
                        lambda end, extra: walk(edge.target, end, assignments+extra)
                    ):
                        return True
            if node.accepting is not None and offset == len(subject):
                record = materialize(assignments)
                if record is not None:
                    result = (node.accepting, record)
                    return True
            return False

        walk(0, 0, ())
        if work.depth != 0:
            raise AssertionError("Unbalanced invocation depth")
        return result, {"calls": work.calls, "events": work.events,
                        "literal_attempts": literal_attempts,
                        "edge_attempts": edge_attempts, "peak_depth": work.peak_depth}

    def sequential(self, subject):
        calls = 0
        for name in RULES:
            calls += 1
            record = self.oracle[name].first_valid_record(subject)
            if record is not None:
                return (name, record), {"calls": calls}
        return None, {"calls": calls}

    def all_reference(self, subject):
        return {name: record for name in RULES
                if (record := self.oracle[name].first_valid_record(subject)) is not None}

    def run(self, mode, subject):
        if mode == "whole":
            return self.sequential(subject)
        if mode == "independent":
            return self.graph(self.independent, subject)
        if mode == "shared":
            return self.graph(self.shared, subject)
        raise ValueError(mode)


def fixtures():
    groups = {}
    for name, filename in zip(RULES, ("conn.log", "dns.log")):
        rows = []
        with (ROOT / "samples" / filename).open(encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\r\n")
                if line and not line.startswith("#"):
                    rows.append(line)
                    if len(rows) == 12:
                        break
        if len(rows) != 12:
            raise AssertionError("Insufficient sample records")
        groups[name] = rows
    cases = []
    for name, rows in groups.items():
        for row in rows:
            cases.append((name, "sample", row))
        original = rows[0].split("\t")
        for label, index, replacement in (
            ("unicode-session", 1, "Cé🙂"),
            ("ipv6-source", 2, "2001:db8::1"),
            ("ipv6-zone", 2, "fe80::1%eth0"),
            ("ipv6-destination-zone", 4, "fe80::2%eth1"),
            ("bad-timestamp", 0, "not-a-number"),
            ("empty-session", 1, ""),
            ("bad-port", 3, "not-a-port"),
            ("bad-destination", 4, "not-an-address"),
        ):
            fields = original.copy()
            fields[index] = replacement
            cases.append((name, label, "\t".join(fields)))
        cases.append((name, "truncated", "\t".join(original[:7])))
        cases.append((name, "empty", ""))
    return cases


class ZeekMotifPilotTests(unittest.TestCase):
    def test_complete_rule_differential_and_measurement(self):
        pilot = Pilot()
        self.assertEqual(len(pilot.independent), 31)
        self.assertEqual(len(pilot.shared), 17)
        self.assertEqual(len(pilot.independent[0].edges), 2)
        self.assertEqual(len(pilot.shared[0].edges), 1)
        self.assertEqual(len(pilot.motifs), 9)
        modes = ("whole", "independent", "shared")
        cases = fixtures()
        observations = []
        for origin, label, subject in cases:
            with self.subTest(origin=origin, label=label, subject=subject):
                expected = pilot.all_reference(subject)
                if label in ("sample", "unicode-session", "ipv6-source", "ipv6-zone",
                             "ipv6-destination-zone"):
                    self.assertIn(origin, expected)
                if label in ("bad-timestamp", "empty-session", "bad-port",
                             "bad-destination", "truncated", "empty"):
                    self.assertEqual(expected, {})
                for name in RULES:
                    actual, _ = pilot.graph(pilot.single[name], subject)
                    if name in expected:
                        self.assertIsNotNone(actual)
                        self.assertEqual(actual[0], name)
                        self.assertEqual(record_key(actual[1]), record_key(expected[name]))
                    else:
                        self.assertIsNone(actual)
                row = {"origin": origin, "label": label, "matching_rules": sorted(expected)}
                for mode in modes:
                    actual, work = pilot.run(mode, subject)
                    if not expected:
                        self.assertIsNone(actual)
                    else:
                        self.assertIsNotNone(actual)
                        self.assertIn(actual[0], expected)
                        self.assertEqual(record_key(actual[1]), record_key(expected[actual[0]]))
                        if len(expected) == 1:
                            self.assertEqual(actual[0], next(iter(expected)))
                    row[mode] = work | {"winner": None if actual is None else actual[0]}
                observations.append(row)

        # Timing cohorts exclude ambiguous matches; do not treat differing
        # winner policies as interchangeable for performance qualification.
        cohorts = {
            "conn": [s for (o,l,s),r in zip(cases,observations)
                     if o == "ZEEK_CONN" and l == "sample" and r["matching_rules"] == [o]],
            "dns": [s for (o,l,s),r in zip(cases,observations)
                    if o == "ZEEK_DNS" and l == "sample" and r["matching_rules"] == [o]],
            "invalid": [s for (_,_,s),r in zip(cases,observations) if not r["matching_rules"]],
        }
        summaries = {}
        for name, subjects in cohorts.items():
            self.assertTrue(subjects, name)
            samples = {m: [] for m in modes}
            totals = {}
            for mode in modes:
                stats = [pilot.run(mode,s)[1] for s in subjects]
                totals[mode] = {k: sum(r[k] for r in stats)
                                for k in stats[0] if k != "peak_depth"}
            for i in range(5):
                for mode in modes[i%3:] + modes[:i%3]:
                    start = time.perf_counter_ns()
                    for _ in range(3):
                        for subject in subjects:
                            pilot.run(mode, subject)
                    samples[mode].append((time.perf_counter_ns()-start)/3/len(subjects)/1000)
            summaries[name] = {"subjects": len(subjects), "totals": totals,
                               "median_us": {m: statistics.median(v) for m,v in samples.items()},
                               "samples_us": samples}
        print("M20_ZEEK " + json.dumps({
            "cases": len(cases), "matched": sum(bool(r["matching_rules"]) for r in observations),
            "ambiguous": sum(len(r["matching_rules"]) > 1 for r in observations),
            "independent_nodes": len(pilot.independent), "shared_nodes": len(pilot.shared),
            "compiled_motif_matchers": len(pilot.motifs), "cohorts": summaries,
            "observations": observations
        }), flush=True)


if __name__ == "__main__":
    unittest.main()
