"""M24: explicitly selected Zeek/Bro entrypoints, shared motif prefixes.

This is a scoped qualification harness, not a general regex decomposer.
Retain the first non-reference expression and its continuation as a suffix.
"""
import json
import unittest

from grok_rule_compiler import GrokRuleCompiler
from reference_normalizer import CompleteRule
from rule_loader import RuleLoader
from test_zeek_motif_pilot import ROOT, REF, Motif, Pilot, fixtures, record_key

ENTRYPOINTS = tuple(sorted(f"{family}_{kind}" for family in ("BRO", "ZEEK")
                           for kind in ("CONN", "DNS", "HTTP", "FILES")))


class FamilyPilot(Pilot):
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
        for name in ENTRYPOINTS:
            compiled = compiler.compile_rule(name, jit=False)
            self.oracle[name] = CompleteRule(compiled.source, compiled.captures, jit=False)
            remaining = definitions[name]
            path = []
            while (token := REF.match(remaining)) is not None and remaining.startswith(r"\t", token.end()):
                key = ("motif", token[0])
                path.extend((key, ("literal", "\t")))
                remaining = remaining[token.end()+2:]
            key = ("suffix", name)
            self.parts[key] = remaining
            path.append(key)
            self.paths[name] = tuple(path)
            for key in path:
                kind, value = key
                if kind == "literal" or key in self.motifs:
                    continue
                synthetic = "M24_PILOT_FRAGMENT"
                if synthetic in definitions:
                    raise AssertionError("Synthetic name collision")
                fragment = GrokRuleCompiler(base, complex_rules | {
                    synthetic: remaining if kind == "suffix" else value})
                self.motifs[key] = Motif(fragment.compile_rule(synthetic, jit=False),
                                         terminal=kind == "suffix")
        self.shared = self.build(ENTRYPOINTS, share=True)
        self.independent = self.build(ENTRYPOINTS, share=False)
        self.single = {name: self.build((name,), share=True) for name in ENTRYPOINTS}

    def all_reference(self, subject):
        return {name: record for name, oracle in self.oracle.items()
                if (record := oracle.first_valid_record(subject)) is not None}


class FamilyQualificationTests(unittest.TestCase):
    def test_family(self):
        pilot = FamilyPilot()
        self.assertEqual(set(pilot.oracle), set(ENTRYPOINTS))
        self.assertEqual(len(pilot.shared[0].edges), 1)
        self.assertLess(len(pilot.shared), len(pilot.independent))
        # Existing real records plus deliberately synthetic HTTP and files
        # records. Optional fields use the documented unset marker.
        common = ["1700000000.123", "C123", "192.0.2.1", "1234",
                  "192.0.2.2", "80"]
        cases = [(origin, subject) for origin, _, subject in fixtures()]
        for family, count in (("ZEEK", 30), ("BRO", 27)):
            cases.append((family+"_HTTP", "\t".join(common+["1"]+["-"]*(count-7))))
        for family in ("ZEEK", "BRO"):
            cases.append((family+"_FILES", "\t".join(
                [common[0], "F123"]+["-"]*21)))
        observed = set()
        ambiguous = rejected = 0
        for origin, subject in cases:
            expected = pilot.all_reference(subject)
            observed.update(expected)
            ambiguous += len(expected)>1
            rejected += not expected
            if origin.endswith(("_HTTP", "_FILES")):
                self.assertIn(origin, expected)
            for name in ENTRYPOINTS:
                actual, _ = pilot.graph(pilot.single[name], subject)
                target = (name, expected[name]) if name in expected else None
                self.assertEqual(record_key(actual), record_key(target), (origin, name))
            for nodes in (pilot.shared, pilot.independent):
                actual, _ = pilot.graph(nodes, subject)
                if expected:
                    self.assertIsNotNone(actual)
                    self.assertIn(actual[0], expected)
                    self.assertEqual(record_key(actual[1]), record_key(expected[actual[0]]))
                else:
                    self.assertIsNone(actual)
        self.assertEqual(observed, set(ENTRYPOINTS))
        print("M24_FAMILY "+json.dumps({"cases":len(cases),"ambiguous":ambiguous,
              "rejected":rejected,"observed":sorted(observed),
              "shared_nodes":len(pilot.shared),"independent_nodes":len(pilot.independent),
              "matchers":len(pilot.motifs)}), flush=True)


if __name__ == "__main__":
    unittest.main()
