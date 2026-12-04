"""M25: registry-derived immutable adjacency in the scoped family pilot.

Ranks belong to motif definitions, not capture destinations or graph nodes.
Composite suffixes have their own registry entries. Unsupported language
relations remain unknown; canonical keys resolve policy ties.
"""
from dataclasses import replace
import json
import unittest

from grok_rule_compiler import GrokRuleCompiler
from priority import PriorityIndex
from rule_loader import RuleLoader
from test_zeek_family import FamilyPilot, ENTRYPOINTS
from test_zeek_motif_pilot import ROOT, fixtures, record_key


def registry_key(key):
    kind, value = key
    if kind == "motif":
        return "base:" + value[2:-1].split(":", 1)[0]
    if kind == "suffix":
        return "composite:" + value
    raise ValueError(key)


def build_registry(pilot):
    loader = RuleLoader(str(ROOT / "patterns"), False)
    base, complex_rules = loader.load()
    if loader.errors:
        raise AssertionError(loader.errors)
    sources = {}
    for key, motif in pilot.motifs.items():
        name = registry_key(key)
        if name in sources:
            continue
        if key[0] == "motif":
            synthetic = "M25_REGISTRY_FRAGMENT"
            if synthetic in base or synthetic in complex_rules:
                raise AssertionError("Synthetic name collision")
            compiler = GrokRuleCompiler(base, complex_rules | {
                synthetic: "%{" + name.split(":", 1)[1] + "}"})
            sources[name] = compiler.compile_rule(synthetic, jit=False).source
        else:
            # Keep exact compiled expression, including assertions and captures.
            # Do not infer language relations by deleting regex syntax.
            sources[name] = motif.probe.pattern.pattern
    return sources


def order_graph(nodes, ranks):
    def order(edge):
        if edge.key[0] == "literal":
            return (0, 0, edge.key)
        return (1, -ranks[registry_key(edge.key)], edge.key)
    return tuple(replace(node, edges=tuple(sorted(node.edges, key=order)))
                 for node in nodes)


class RegistryPriorityTests(unittest.TestCase):
    def test_family_registry(self):
        pilot = FamilyPilot()
        sources = build_registry(pilot)
        ranks = PriorityIndex().bulk_build(sources)
        self.assertEqual(ranks, PriorityIndex().bulk_build(
            dict(reversed(tuple(sources.items())))))
        ordered = order_graph(pilot.shared, ranks)
        self.assertEqual(ordered, order_graph(ordered, ranks))
        self.assertEqual(ordered, order_graph(
            pilot.build(tuple(reversed(ENTRYPOINTS)), share=True), ranks))
        self.assertEqual(len(ordered), len(pilot.shared))
        for before, after in zip(pilot.shared, ordered):
            self.assertEqual(before.accepting, after.accepting)
            self.assertEqual(set(before.edges), set(after.edges))
        # Capture destinations must not alter base-motif priority.
        self.assertEqual(registry_key(("motif", "%{IP:[source][ip]}")),
                         registry_key(("motif", "%{IP:[destination][ip]}")))
        changed = ambiguous = 0
        for _, _, subject in fixtures():
            expected = pilot.all_reference(subject)
            actual, _ = pilot.graph(ordered, subject)
            previous, _ = pilot.graph(pilot.shared, subject)
            if expected:
                self.assertIsNotNone(actual)
                self.assertIn(actual[0], expected)
                self.assertEqual(record_key(actual[1]), record_key(expected[actual[0]]))
            else:
                self.assertIsNone(actual)
            ambiguous += len(expected) > 1
            changed += record_key(actual) != record_key(previous)
        print("M25_REGISTRY " + json.dumps({
            "ranks": ranks, "nodes": len(ordered),
            "reordered_nodes": sum(a.edges != b.edges for a,b in zip(pilot.shared, ordered)),
            "ambiguous": ambiguous, "changed_results": changed}), flush=True)

    def test_inclusion_and_policy(self):
        ranks = PriorityIndex().bulk_build({"narrow": "[0-9]", "wide": "[0-9]+",
                                            "same": "[0-9]"},
                                           {"wide": 100})
        self.assertGreater(ranks["narrow"], ranks["wide"])
        self.assertEqual(ranks["narrow"], ranks["same"])


if __name__ == "__main__":
    unittest.main()
