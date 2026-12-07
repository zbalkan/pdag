"""REG09: accounting controls without starting Logstash."""
import unittest

from pir_native_corpus import classify_agreements


class NativeCorpusAccountingTests(unittest.TestCase):
    def test_positive_negative_and_unqualified_are_distinct(self):
        def row(positive,negative,mismatch):
            return {"compared":positive+negative+mismatch,
                    "positive_agreements":positive,"negative_agreements":negative,
                    "mismatches":mismatch}
        coverage={"P":row(2,1,0),"N":row(0,3,0),
                  "M":row(1,1,1),"E":row(0,0,0)}
        self.assertEqual(classify_agreements(coverage),(["P"],["N"]))
