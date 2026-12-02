import unittest

from grok_type_builder import GrokTypeBuilder
from priority import Relation, compare, union_inclusions


class UnionTests(unittest.TestCase):
    def test_isolated_union_with_assertions(self):
        raw = {"A": r"(?<!x)a", "B": "b", "UNION": "(?:%{A}|%{B})"}
        builder = GrokTypeBuilder(raw)
        builder.build_registry()
        expanded = builder.expanded_patterns
        self.assertIs(compare(expanded["A"], expanded["UNION"]), Relation.UNKNOWN)
        self.assertEqual(union_inclusions(expanded, raw), {("A", "UNION"), ("B", "UNION")})
        self.assertGreater(builder.priority_registry["A"], builder.priority_registry["UNION"])
        self.assertGreater(builder.priority_registry["B"], builder.priority_registry["UNION"])

    def test_cross_branch_reference_is_not_proven(self):
        raw = {"A": r"(a)\1", "B": "b", "UNION": "(?:%{A}|%{B})"}
        builder = GrokTypeBuilder(raw)
        builder.build_registry()
        self.assertEqual(union_inclusions(builder.expanded_patterns, raw), set())

    def test_unverified_expansion_is_not_proven(self):
        self.assertEqual(union_inclusions({"A": "a", "B": "b", "U": "c"},
                                          {"U": "(?:%{A}|%{B})"}), set())

    def test_unknown_proof_features(self):
        self.assertIs(compare(r"\v", r"\n"), Relation.UNKNOWN)
        self.assertIs(compare(r"[^\s\S]", ""), Relation.UNKNOWN)


    def test_unusual_class_is_not_structurally_proven(self):
        raw = {"A": "[]a]", "B": "b", "UNION": "(?:%{A}|%{B})"}
        builder = GrokTypeBuilder(raw)
        builder.build_registry()
        self.assertEqual(union_inclusions(builder.expanded_patterns, raw), set())
