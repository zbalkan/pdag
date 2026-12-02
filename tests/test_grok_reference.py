"""Reference qualification against the repository's existing ECS definitions.

patterns/grok-patterns matches upstream blob 119f5bd400aaf5f955467d61978a4e3830c1e78e.
These witness tests demonstrate concrete distinctions, not general inclusion.
"""
from pathlib import Path
import unittest

from grok_type_builder import GrokTypeBuilder
from priority import Relation, compare, union_inclusions
from rule_loader import RuleLoader


ROOT = Path(__file__).resolve().parents[1]


def definitions(path):
    result = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            name, source = line.split(None, 1)
            result[name] = source
    return result


class ReferencePatterns(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        core = definitions(ROOT / "patterns/grok-patterns")
        zeek = definitions(ROOT / "patterns/zeek")
        names = (
            "USERNAME", "USER", "INT", "POSINT", "NONNEGINT", "WORD",
            "NOTSPACE", "SPACE", "DATA", "GREEDYDATA", "ZEEK_BOOL",
            "ZEEK_DATA", "IPV4", "IPV6", "IP", "MAC", "CISCOMAC",
            "COMMONMAC", "WINDOWSMAC", "MONTHNUM", "MONTHNUM2",
        )
        sources = core | zeek
        cls.builder = GrokTypeBuilder({name: sources[name] for name in names})
        cls.registry = cls.builder.build_registry()

    def test_reference_witnesses(self):
        for narrow, broad, shared, distinction in [
            ("POSINT", "NONNEGINT", "1", "0"),
            ("NONNEGINT", "INT", "0", "-1"),
            ("IPV4", "IP", "192.0.2.1", "::1"),
            ("IPV6", "IP", "::1", "192.0.2.1"),
            ("COMMONMAC", "MAC", "00:11:22:33:44:55", "0011.2233.4455"),
            ("CISCOMAC", "MAC", "0011.2233.4455", "00-11-22-33-44-55"),
            ("WINDOWSMAC", "MAC", "00-11-22-33-44-55", "00:11:22:33:44:55"),
            ("MONTHNUM2", "MONTHNUM", "01", "1"),
            ("WORD", "NOTSPACE", "tcp", "!"),
            ("ZEEK_BOOL", "WORD", "T", "TCP"),
        ]:
            with self.subTest(narrow=narrow, broad=broad):
                a, b = self.registry[narrow], self.registry[broad]
                self.assertIsNotNone(a.fullmatch(shared))
                self.assertIsNotNone(b.fullmatch(shared))
                self.assertIsNone(a.fullmatch(distinction))
                self.assertIsNotNone(b.fullmatch(distinction))

    def test_context_and_line_domain(self):
        self.assertIsNotNone(self.registry["INT"].fullmatch("-1"))
        self.assertIsNone(self.registry["WORD"].fullmatch("-1"))
        self.assertIsNotNone(self.registry["WORD"].fullmatch("tcp"))
        self.assertIsNone(self.registry["INT"].fullmatch("tcp"))
        self.assertIsNotNone(self.registry["ZEEK_DATA"].fullmatch("\n"))
        self.assertIsNone(self.registry["DATA"].fullmatch("\n"))
        self.assertIsNotNone(self.registry["DATA"].fullmatch("\t"))
        self.assertIsNone(self.registry["ZEEK_DATA"].fullmatch("\t"))

    def test_catch_all_equivalence(self):
        p = self.builder.expanded_patterns
        self.assertIs(compare(p["DATA"], p["GREEDYDATA"]), Relation.EQUIVALENT)
        self.assertEqual(self.builder.priority_registry["DATA"],
                         self.builder.priority_registry["GREEDYDATA"])

    def test_full_base_library(self):
        loader = RuleLoader(str(ROOT / "patterns"), False)
        base, complex_rules = loader.load()
        self.assertFalse(loader.errors, loader.errors)
        self.assertTrue(base)
        self.assertIn("ZEEK_CONN", complex_rules)
        registry = GrokTypeBuilder(base).build_registry()
        self.assertEqual(set(registry), set(base))

    def test_priority_coverage_report(self):
        loader = RuleLoader(str(ROOT / "patterns"), False)
        base, _ = loader.load()
        builder = GrokTypeBuilder(base)
        builder.build_registry()
        reversed_builder = GrokTypeBuilder(dict(reversed(list(base.items()))))
        reversed_builder.build_registry()
        self.assertEqual(builder.priority_registry, reversed_builder.priority_registry)
        self.assertEqual(builder.expanded_patterns, reversed_builder.expanded_patterns)
        cases = [
            ("POSINT", "NONNEGINT"), ("NONNEGINT", "INT"),
            ("IPV4", "IP"), ("IPV6", "IP"),
            ("COMMONMAC", "MAC"), ("CISCOMAC", "MAC"),
            ("WINDOWSMAC", "MAC"), ("MONTHNUM2", "MONTHNUM"),
            ("WORD", "NOTSPACE"), ("ZEEK_BOOL", "WORD"),
        ]
        counts = {"proven": 0, "structural_inclusion": 0, "unknown": 0,
                  "correct": 0, "reversed": 0, "tied": 0}
        unions = union_inclusions(builder.expanded_patterns, base)
        for narrow, broad in cases:
            relation = compare(builder.expanded_patterns[narrow],
                               builder.expanded_patterns[broad])
            a, b = builder.priority_registry[narrow], builder.priority_registry[broad]
            result = "correct" if a > b else "reversed" if a < b else "tied"
            counts[result] += 1
            if relation is Relation.STRICT_SUBSET:
                counts["proven"] += 1
                self.assertGreater(a, b)
            elif (narrow, broad) in unions:
                counts["structural_inclusion"] += 1
                self.assertGreater(a, b)
            else:
                self.assertIs(relation, Relation.UNKNOWN)
                counts["unknown"] += 1
            print(f"PRECEDENCE {narrow} > {broad}: {relation.name}, {result} ({a}, {b})")
        print(f"PRIORITY COVERAGE: {len(base)} base patterns; {counts}")
