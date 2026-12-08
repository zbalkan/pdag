import unittest

from pir_ir import Lowerer, fullmatch
from pir_resource_profile import profile, compare


class ResourceProfileTests(unittest.TestCase):
    def test_instrumentation_preserves_result(self):
        op = Lowerer({"R":"(?<x>a+)a"}).rule("R")
        result = profile(lambda t,b: fullmatch(op,t,b),b"aaa")
        self.assertEqual(result["status"],"accepted")
        self.assertEqual(result["result"],fullmatch(op,b"aaa"))
        self.assertGreater(result["work"],0)
        self.assertGreater(result["unique_states"],0)

    def test_interning_preserves_work(self):
        result = compare({"R":"(?:a|aa)+b"},"R",b"aaaa!")
        self.assertEqual(result["owned_ir"]["status"],"rejected")
        self.assertEqual(result["owned_ir"]["work"],result["interned_ir"]["work"])
        self.assertGreater(result["interned_ir"]["repeated_entries"],0)

    def test_resource_outcome_is_not_rejection(self):
        op = Lowerer({"R":"(?:a|aa)+b"}).rule("R")
        result = profile(lambda t,b: fullmatch(op,t,b),b"a"*30+b"!")
        self.assertEqual(result["status"],"resource")
        self.assertEqual(result["work"],100000)
        self.assertEqual(fullmatch(op,b"ab"),())
