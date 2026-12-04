"""C03: apply the actual registry to the existing M25 family pilot.

Ranks belong to motif definitions, not capture destinations or graph nodes.
Composite suffixes have their own registry entries. Unsupported language
relations remain unknown; canonical keys resolve policy ties.
"""
from dataclasses import replace
import json
import unittest

from motif_registry import load_registry
from priority import PriorityIndex
from test_zeek_family import FamilyPilot, ENTRYPOINTS
from test_zeek_motif_pilot import ROOT, fixtures, record_key


def registry_key(key):
    kind, value = key
    if kind == "motif":
        return value[2:-1].split(":", 1)[0]
    if kind == "suffix":
        return "M25_SUFFIX_" + value
    raise ValueError(key)


def build_registry(pilot):
    generated = {registry_key(key): source for key, source in pilot.parts.items()}
    return load_registry(str(ROOT / "patterns"), ENTRYPOINTS, generated=generated)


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
        registry = build_registry(pilot)
        self.assertEqual(registry.entrypoints, ENTRYPOINTS)
        self.assertEqual(sum(m.role == "base" for m in registry.entries.values()), 171)
        self.assertEqual(sum(m.role == "complex" for m in registry.entries.values()), 191)
        self.assertEqual(sum(m.role == "composite" for m in registry.entries.values()), 8)
        self.assertEqual(registry.entries["ZEEK_FILES_RX_HOSTS"].role, "complex")
        self.assertEqual(registry.entries["ZEEK_FILES_TX_HOSTS"].role, "complex")
        for key in pilot.parts:
            motif = registry.entries[registry_key(key)]
            self.assertEqual(pilot.motifs[key].probe.pattern.pattern,
                             "(?:(?:" + motif.compiled.source + r")\z)(?C1)")
            self.assertNotIn("(?C1)", motif.semantic_source)
        ranks = {name: motif.rank for name, motif in registry.entries.items()}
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
        print("C03_FAMILY_REGISTRY " + json.dumps({
            "registry_entries": len(ranks),
            "ranks": {name: ranks[name] for name in sorted({registry_key(k) for k in pilot.motifs})},
            "nodes": len(ordered),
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
