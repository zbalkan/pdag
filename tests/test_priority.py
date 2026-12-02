import itertools
import unittest

from priority import PriorityIndex, Relation, compare


class PriorityTests(unittest.TestCase):
    def test_strict_inclusion(self):
        for narrow, broad in [
            ("a", "a|b"), ("a|b", "a|b|c"), ("[TF]", "[A-Z]"),
            ("[a-z]{1,10}", "[a-z]+"), ("[a-z]+", "[a-z]*"),
            ("[A-Z]", "[A-Za-z0-9_]+"),
        ]:
            with self.subTest(narrow=narrow, broad=broad):
                self.assertIs(compare(narrow, broad), Relation.STRICT_SUBSET)
                self.assertIs(compare(broad, narrow), Relation.STRICT_SUPERSET)

    def test_equivalence(self):
        for a, b in [("a", "(?:a)"), ("[ab]", "a|b"),
                     ("[a-z]*", "[a-z]*?"), ("a{0}", "")]:
            self.assertIs(compare(a, b), Relation.EQUIVALENT)

    def test_catch_all_equivalence(self):
        self.assertIs(compare(".*", ".*?"), Relation.EQUIVALENT)
        ranks = PriorityIndex().bulk_build({"DATA": ".*?", "GREEDYDATA": ".*"})
        self.assertEqual(ranks["DATA"], ranks["GREEDYDATA"])

    def test_disjoint_overlap_unknown(self):
        self.assertIs(compare("a|b", "b|c"), Relation.OVERLAPPING)
        self.assertIs(compare("[a-z]", "[0-9]"), Relation.DISJOINT)
        self.assertIs(compare(r"\b\w+\b", "[TF]"), Relation.UNKNOWN)
        self.assertIs(compare("(a)", "a"), Relation.UNKNOWN)
        self.assertIs(compare("a++", "a+"), Relation.UNKNOWN)

    def test_rank_stability_and_overrides(self):
        entries = [("A", "a"), ("ALIAS", "(?:a)"), ("B", "a|b"), ("Z", ".*")]
        index = PriorityIndex()
        expected = index.bulk_build(dict(entries))
        self.assertGreater(expected["A"], expected["B"])
        self.assertGreater(expected["B"], expected["Z"])
        self.assertEqual(expected["A"], expected["ALIAS"])
        for permutation in itertools.permutations(entries):
            self.assertEqual(index.bulk_build(dict(permutation)), expected)
        ranks = index.bulk_build(dict(entries), {"B": 100})
        self.assertGreater(ranks["A"], ranks["B"])
        with self.assertRaises(ValueError):
            index.bulk_build(dict(entries), {"missing": 1})
        with self.assertRaises(ValueError):
            index.bulk_build(dict(entries), {"A": 1, "ALIAS": 2})


if __name__ == "__main__":
    unittest.main()
