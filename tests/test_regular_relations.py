"""Finite differential qualification of the proof fragment against PCRE2."""
import itertools
import unittest

import pcre2

from priority import Relation, compare


class ProofFragmentTests(unittest.TestCase):
    def test_finite_languages_exhaustively(self):
        sources = ["", "a", "a|b", "a[ab]", "[ab]{0,2}", "(?:a?b){0,2}",
                   "(?:ab|ba)", "(a|b){1,2}", "a{0}", "[a-b]", "a??"]
        subjects = ["".join(chars) for length in range(5)
                    for chars in itertools.product("ab", repeat=length)]
        languages = {source: {value for value in subjects if pcre2.fullmatch(source, value)}
                     for source in sources}
        for left, right in itertools.product(sources, repeat=2):
            a, b = languages[left], languages[right]
            expected = (Relation.EQUIVALENT if a == b else
                        Relation.STRICT_SUBSET if a < b else
                        Relation.STRICT_SUPERSET if a > b else
                        Relation.OVERLAPPING if a & b else Relation.DISJOINT)
            self.assertIs(compare(left, right), expected, (left, right))

    def test_default_unicode_predicates(self):
        # Direct witnesses for every non-ASCII partition, not just
        # implications that would also hold with ASCII-only predicates.
        for value, expected in (
            ("١", (True, True, False)),
            ("é", (False, True, False)),
            ("\u2003", (False, False, True)),
            ("☃", (False, False, False)),
        ):
            with self.subTest(value=value):
                actual = tuple(pcre2.fullmatch(predicate, value) is not None
                               for predicate in (r"\d", r"\w", r"\s"))
                self.assertEqual(actual, expected)
        self.assertIs(compare(r"[0-9]+", r"\d+"), Relation.STRICT_SUBSET)
        for value in ("0", "é", "β", "١", "\u0301", "\u2003", "!", " "):
            word = pcre2.fullmatch(r"\w", value) is not None
            digit = pcre2.fullmatch(r"\d", value) is not None
            space = pcre2.fullmatch(r"\s", value) is not None
            self.assertFalse(word and space, value)
            self.assertFalse(digit and not word, value)
            self.assertEqual(pcre2.fullmatch(r"\b\w+\b", value) is not None, word)
        self.assertIs(compare(r"\d+", r"\w+"), Relation.STRICT_SUBSET)
        self.assertIs(compare(r"\w+", r"\S+"), Relation.STRICT_SUBSET)
