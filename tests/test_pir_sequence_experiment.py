import unittest
from itertools import product
from unittest.mock import patch

import pir_ir
from pir_ir import Budget, Lowerer, candidates
from pir_compiled import compile_rules
from pir_candidate_graph import matches
from pir_sequence_experiment import failed_sequence, failed_graph, run_variant


class SequenceExperimentTests(unittest.TestCase):
    def test_exact_streams(self):
        for source in ("(?:a|aa)(?:a|aa)b", "(?<x>a|aa)(?<y>a|aa)b",
                       "(?<x>a|aa)(?:a|aa)", "(?>(a|aa))a",
                       "(?:a|aa)+b", "(?:a?){0,1}a", "(?=a)a|aa",
                       "(?<x>a*)a(?<y>a*)", "(?<x>a?)a(?<x>a?)"):
            op = Lowerer({"R":source}).rule("R")
            compiled = compile_rules({"R":source},("R",))
            for n in range(6):
                for chars in product(b"ab",repeat=n):
                    text = bytes(chars)
                    for start in range(n+1):
                        expected = list(candidates(op,text,start,Budget()))
                        for full in (True,False):
                            original = list(matches(compiled.nodes,text,start,full=full))
                            with patch.object(pir_ir,"_candidates",failed_sequence):
                                actual = list(failed_graph(compiled.nodes,text,start,full=full))
                                self.assertEqual(list(candidates(op,text,start,Budget())),expected)
                            self.assertEqual(actual,original,(source,text,start,full))

    def test_extraction_rejection_does_not_cache_syntax(self):
        compiled = compile_rules({"R":"(?<x>a|aa)(?<x>a|aa)"} ,("R",))
        for text in (b"aa",b"aaa",b"aaaa"):
            baseline = run_variant(compiled,text,"baseline")
            result = run_variant(compiled,text,"sequence")
            self.assertEqual(result["record"],baseline["record"])

    def test_ambiguous_failed_suffix(self):
        compiled = compile_rules({"R":"(?:a|aa)"*20+"b"},("R",))
        text = b"a"*25+b"!"
        self.assertEqual(run_variant(compiled,text,"baseline")["status"],"resource")
        result = run_variant(compiled,text,"sequence")
        self.assertEqual(result["status"],"rejected")
        self.assertLess(result["work"],100000)

    def test_saturation(self):
        compiled = compile_rules({"R":"(?:a|aa)"*6+"b"},("R",))
        text = b"a"*8+b"!"
        with patch("pir_sequence_experiment.MAX_STATES",1):
            self.assertEqual(run_variant(compiled,text,"sequence")["status"],"rejected")

    def test_native_resource_is_inconclusive(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from search_budget import NormalizationResourceError
        from pir_sequence_experiment import native_outcome
        import pcre2
        for exc in (NormalizationResourceError("conversion limit"), pcre2.LibraryError(-47)):
            oracle = SimpleNamespace(first_valid_record=Mock(side_effect=exc))
            outcome = native_outcome(oracle,"a")
            self.assertEqual(outcome["status"],"resource")
            self.assertNotIn("record",outcome)
        oracle = SimpleNamespace(first_valid_record=Mock(return_value=None))
        self.assertEqual(native_outcome(oracle,"a"),{"status":"rejected","record":None})
        oracle.first_valid_record.side_effect = ValueError("unexpected defect")
        with self.assertRaisesRegex(ValueError,"unexpected defect"):
            native_outcome(oracle,"a")
