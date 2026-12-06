"""C05 production family qualification and corpus decomposition inventory.

The whole-rule reference shares compiler expansion but not traversal or
extraction. Canonical fixtures independently qualify expansion. An independent
per-rule trace oracle qualifies exact candidate-first ambiguity winners.
"""
from collections import Counter
import json
import unittest
from dataclasses import replace

from motif_graph_builder import build_motif_graph, decompose
from reference_normalizer import CompleteRule
from reference_precedence import make_rule_trace, reference_ranks, trace_winner
from rule_loader import RuleLoader
from test_zeek_family import ENTRYPOINTS
from test_zeek_motif_pilot import ROOT, fixtures, record_key


def family_cases():
    common = ["1700000000.123", "C123", "192.0.2.1", "1234",
              "192.0.2.2", "80"]
    cases = [(origin, label, subject) for origin, label, subject in fixtures()]
    for family, count in (("ZEEK", 30), ("BRO", 27)):
        cases.append((family+"_HTTP", "synthetic-http",
                      "\t".join(common+["1"]+["-"]*(count-7))))
    for family in ("ZEEK", "BRO"):
        cases.append((family+"_FILES", "synthetic-files",
                      "\t".join([common[0], "F123"]+["-"]*21)))
    # Exercise the capture-bearing unnamed Zeek host-list references,
    # not just the unset marker used by the earlier family fixture.
    for label, tx, rx in (
        ("single-hosts", "192.0.2.1", "192.0.2.2"),
        ("multiple-hosts", "192.0.2.1,192.0.2.3", "192.0.2.2,192.0.2.4"),
    ):
        cases.append(("ZEEK_FILES", label,
                      "\t".join([common[0], "F123", tx, rx]+["-"]*19)))
    return cases


class ProductionFamilyTests(unittest.TestCase):
    def test_family_and_decomposition_inventory(self):
        loader = RuleLoader(str(ROOT / "patterns"), False)
        base, complex_ = loader.load()
        self.assertFalse(loader.errors, loader.errors)
        graph, registry = build_motif_graph(base, complex_, ENTRYPOINTS)
        ranks, evidence = reference_ranks(registry)
        self.assertEqual({name: motif.rank for name, motif in registry.entries.items()}, ranks)
        print("C06_RANK_CERTIFICATE " + json.dumps(evidence, sort_keys=True), flush=True)
        self.assertEqual(registry.entrypoints, ENTRYPOINTS)
        self.assertEqual({name for node in graph.nodes for name in node.accepting},
                         set(ENTRYPOINTS))
        self.assertEqual(len(graph.nodes[0].edges), 1)
        reverse, _ = build_motif_graph(base, complex_, reversed(ENTRYPOINTS))

        def topology(g):
            return [(n.accepting, [(e.target, e.priority, e.order_key) for e in n.edges])
                    for n in g.nodes]

        self.assertEqual(topology(graph), topology(reverse))
        single = {name: build_motif_graph(base, complex_, (name,))[0]
                  for name in ENTRYPOINTS}
        uncached = replace(graph, failure_reusable=frozenset())
        uncached_single = {name: replace(g, failure_reusable=frozenset())
                           for name, g in single.items()}
        independent_nodes = 1 + sum(len(g.nodes)-1 for g in single.values())
        self.assertLess(len(graph.nodes), independent_nodes)
        oracle = {name: CompleteRule(registry.entries[name].compiled.source,
                                     registry.entries[name].compiled.captures, jit=False)
                  for name in ENTRYPOINTS}

        trace = {name: make_rule_trace(base, complex_, registry, name)
                 for name in ENTRYPOINTS}
        for left, right in (("BRO_DATA", "ZEEK_DATA"), ("BRO_BOOL", "ZEEK_BOOL")):
            self.assertEqual(registry.entries[left].rank, registry.entries[right].rank)

        cases = family_cases()

        observed = set()
        winners = Counter()
        ambiguous = rejected = 0
        ambiguity_evidence = []
        for index, (origin, label, subject) in enumerate(cases):
            with self.subTest(origin=origin, label=label, subject=subject):
                expected = {name: record for name, ref in oracle.items()
                            if (record := ref.first_valid_record(subject)) is not None}
                observed.update(expected)
                ambiguous += len(expected) > 1
                rejected += not expected
                if label.startswith("synthetic-") or label.endswith("-hosts"):
                    self.assertIn(origin, expected)
                if label.endswith("-hosts"):
                    self.assertEqual(expected[origin]["server"]["ip"], "192.0.2.1")
                    self.assertEqual(expected[origin]["client"]["ip"], "192.0.2.2")
                    if label == "multiple-hosts":
                        self.assertEqual(expected[origin]["zeek"]["files"]["tx_hosts"],
                                         "192.0.2.1,192.0.2.3")
                        self.assertEqual(expected[origin]["zeek"]["files"]["rx_hosts"],
                                         "192.0.2.2,192.0.2.4")
                for name, g in single.items():
                    target = (name, expected[name]) if name in expected else None
                    self.assertEqual(record_key(g.normalize_with_rule(subject)),
                                     record_key(target), name)
                    self.assertEqual(record_key(uncached_single[name].normalize_with_rule(subject)),
                                     record_key(target), name)
                actual = graph.normalize_with_rule(subject)
                self.assertEqual(record_key(actual),
                                 record_key(uncached.normalize_with_rule(subject)))
                self.assertEqual(record_key(actual),
                                 record_key(reverse.normalize_with_rule(subject)))
                if expected:
                    self.assertIsNotNone(actual)
                    if len(expected) > 1:
                        # Failed rules cannot change the first successful path
                        # under fixed ranks in a normally completed search.
                        traces = {name: trace[name](subject) for name in expected}
                        for name, result in traces.items():
                            self.assertIsNotNone(result, name)
                            self.assertEqual(record_key(result[1]), record_key(expected[name]))
                        winner = trace_winner(traces)
                        ambiguity_evidence.append({
                            "case": index, "origin": origin, "label": label,
                            "eligible": sorted(expected), "winner": winner,
                        })
                    else:
                        winner = next(iter(expected))
                    self.assertEqual(record_key(actual), record_key((winner, expected[winner])))
                    winners[winner] += 1
                else:
                    self.assertIsNone(actual)
        self.assertEqual(observed, set(ENTRYPOINTS))
        self.assertEqual(len(ambiguity_evidence), ambiguous)
        self.assertEqual(ambiguous, 21)
        print("C06_FAMILY_AMBIGUITIES " + json.dumps(ambiguity_evidence, sort_keys=True),
              flush=True)
        edges = [edge for node in graph.nodes for edge in node.edges]
        print("C05_PRODUCTION_FAMILY " + json.dumps({
            "cases": len(cases), "matched": len(cases)-rejected,
            "ambiguous": ambiguous, "rejected": rejected, "winners": dict(winners),
            "shared_nodes": len(graph.nodes), "independent_nodes": independent_nodes,
            "edges_by_kind": dict(Counter(e.order_key[0] for e in edges)),
            "unique_matchers": len({id(e.matcher) for e in edges}),
            "generated_composites": sum(m.role == "composite" for m in registry.entries.values()),
        }, sort_keys=True), flush=True)

        # Audit all capture-bearing definitions, without treating them as
        # eligible entrypoints. This measures decomposition, not runtime coverage.
        inventory = Counter()
        first_composite_starts = Counter()
        whole_composites = []
        largest_first_composites = []
        for name in sorted(complex_):
            motif = registry.entries[name]
            path = decompose(motif.raw_source, motif.compiled.source)
            inventory["definitions"] += 1
            counts = Counter(p.kind for p in path)
            inventory.update(counts)
            self.assertLessEqual(counts["motif"] + counts["composite"], 32)
            inventory["with_independent_motif"] += counts["motif"] > 0
            inventory["fully_decomposed"] += counts["composite"] == 0
            if len(path) == 1 and path[0].kind == "composite":
                whole_composites.append(name)
            if counts["composite"]:
                inventory["continuing_composites"] += sum(
                    p.kind == "composite" and not p.terminal for p in path)
                first = next(p.source for p in path if p.kind == "composite")
                # Classify the first retained syntax, not the reason a split
                # is unsafe. The whole-rule alternation guard can retain more.
                start = ("group" if first.startswith("(") else
                         "reference" if first.startswith("%{") else
                         "escape" if first.startswith("\\") else
                         "class" if first.startswith("[") else
                         "assertion" if first.startswith(("^", "$")) else "other")
                first_composite_starts[start] += 1
                largest_first_composites.append((len(first), name, len(motif.raw_source)))
        self.assertEqual(inventory["definitions"], len(complex_))
        self.assertGreater(inventory["with_independent_motif"], 0)
        print("C05_DECOMPOSITION_INVENTORY " + json.dumps({
            "counts": dict(inventory), "first_composite_starts": dict(first_composite_starts),
            "whole_composites": whole_composites,
            "largest_first_composites": sorted(largest_first_composites, reverse=True)[:10],
        }, sort_keys=True), flush=True)
