import unittest
from itertools import product
from unittest.mock import patch

import pir_ir
from pir_ir import Budget, Lowerer, candidates, fullmatch
from pir_repeat_experiment import collapsed_repeat, distinct, outcomes


class RepeatExperimentTests(unittest.TestCase):
    def test_ordered_distinct_candidate_streams(self):
        for source in ("(?:a|aa)+", "(?:a|aa)+?", "(?:a|aa){1,3}",
                       "(?:a|aa){1,3}?", "(?:a|aa){2,}", "(?:a|aa)*",
                       "(?<x>(?:a|aa)+)a", "(?>(?:a|aa)+)a",
                       "(?:a|aa)++a", "(?:(?=a)a|aa)+",
                       "(?:(?<x>a))?", "(?:a?){0,1}"):
            op = Lowerer({"R":source}).rule("R")
            for n in range(7):
                for chars in product(b"ab",repeat=n):
                    text = bytes(chars)
                    for start in range(len(text)+1):
                        baseline = distinct(candidates(op,text,start,Budget()))
                        with patch.object(pir_ir,"repeated",collapsed_repeat):
                            actual = distinct(candidates(op,text,start,Budget()))
                        self.assertEqual(actual,baseline,(source,text,start))

    def test_ambiguous_rejection_under_existing_budget(self):
        result = outcomes({"R":"(?:a|aa)+b"},"R",b"a"*64+b"!")
        for mode in result.values():
            self.assertEqual(mode["baseline"]["status"],"resource")
            self.assertEqual(mode["collapsed"]["status"],"rejected")
            self.assertLess(mode["collapsed"]["work"],100000)

    def test_cache_saturation_preserves_candidates(self):
        op = Lowerer({"R":"(?:a|aa){1,4}"}).rule("R")
        text = b"aaaaaa"
        baseline = distinct(candidates(op,text,0,Budget()))
        with patch("pir_repeat_experiment.MAX_STATES",1), patch.object(
                pir_ir,"repeated",collapsed_repeat):
            self.assertEqual(distinct(candidates(op,text,0,Budget())),baseline)
