"""REG06–08 integrated controls. Narrow IR; no implicit production policy."""
from itertools import product
import unittest

from pir_compiled import compile_rules, independent
from pir_ir import Lowerer, Budget
from pir_inventory import Unsupported
from search_budget import NormalizationResourceError


class CompiledTests(unittest.TestCase):
    def test_typed_and_transactional(self):
        defs={"D":"[0-9]+","R":"%{D:[a][b]:int};%{D:port:int}",
              "A":"%{D:x:int} %{D:x:int}", "B":"%{D:a} %{D:b}"}
        graph=compile_rules(defs,["R"])
        self.assertEqual(graph.normalize(b"12;3"),("R",{"a":{"b":12},"port":3}))
        self.assertIsNone(graph.normalize(b"12;x"))
        graph=compile_rules(defs,["A","B"])
        self.assertEqual(graph.normalize(b"12 13"),("B",{"a":"12","b":"13"}))
        self.assertEqual(graph.normalize(b"12 12"),("A",{"x":12}))

    def test_conversion_rejection_resumes(self):
        graph=compile_rules({"R":"%{D:x:int}%{D:y}","D":"[0-9]*"},["R"])
        self.assertEqual(graph.normalize(b"12"),("R",{"x":12,"y":""}))
        self.assertIsNone(graph.normalize(b""))
        graph=compile_rules({"R":"(?<x>a)|%{D:x:int}","D":"[0-9]+"},["R"])
        self.assertEqual(graph.normalize(b"2"),("R",{"x":2}))

    def test_specialization_exhaustive(self):
        for source in ("%{D:x};", "%{D:x}3", "%{D:x}", "(?<x>[ab]+)c",
                       "(?<x>a*?)b", "(?<x>a*)b", "%{D:x};%{D:y}"):
            graph=compile_rules({"R":source,"D":"[0-9]+"},["R"])
            for n in range(5):
                for chars in product(b"ab13;",repeat=n):
                    text=bytes(chars)
                    self.assertEqual(graph.normalize(text,specialize=True),
                                     graph.normalize(text), (source,text))
        safe=compile_rules({"R":"(?<x>[0-9]+);"},["R"])
        unsafe=compile_rules({"R":"(?<x>[0-9]+)3"},["R"])
        self.assertTrue(safe.eligible)
        self.assertFalse(unsafe.eligible)
        self.assertEqual(unsafe.normalize(b"123",specialize=True),("R",{"x":"12"}))
        # Deliberately measure resource semantics separately. With a
        # sufficient budget, skipped failing endpoints cannot change output.
        a,b=Budget(),Budget()
        self.assertIsNone(safe.normalize(b"1"*100+b"!",budget=a))
        self.assertIsNone(safe.normalize(b"1"*100+b"!",specialize=True,budget=b))
        self.assertGreater(b.remaining,a.remaining)

    def test_shared_branch_does_not_specialize_unsafely(self):
        graph=compile_rules({"A":"(?<x>[0-9]+);","B":"(?<x>[0-9]+)3"},["A","B"])
        self.assertFalse(graph.eligible)
        self.assertEqual(graph.normalize(b"123",specialize=True),("B",{"x":"12"}))

    def test_local_precedence_and_permutation(self):
        defs={"A":"(?<w>[a-z]+)", "Z":"(?<n>[ab]+)", "X":"(?<x>[abc]+)"}
        ordinary=compile_rules(defs,["A","Z","X"])
        local=compile_rules(defs,["A","Z","X"],local=True)
        reverse=compile_rules(defs,["X","Z","A"],local=True)
        self.assertEqual(ordinary.normalize(b"a"),("A",{"w":"a"}))
        self.assertEqual(local.normalize(b"a"),("Z",{"n":"a"}))
        self.assertEqual(local.normalize(b"c"),("X",{"x":"c"}))
        self.assertEqual(local.normalize(b"z"),("A",{"w":"z"}))
        self.assertEqual(local.nodes,reverse.nodes)
        self.assertEqual(local.local_pairs,3)
        self.assertEqual(local.local_constraints,3)

    def test_explicit_config_and_resource(self):
        for rules in ([],["R","R"],["MISSING"],"R"):
            with self.assertRaises(ValueError):
                compile_rules({"R":"a"},rules)
        with self.assertRaises(Unsupported):
            compile_rules({"R":"(?<=a+)b"},["R"])
        graph=compile_rules({"R":"(?<x>a+)"},["R"])
        with self.assertRaises(NormalizationResourceError):
            graph.normalize(b"aaa",budget=Budget(1))
        self.assertEqual(graph.normalize(b"aaa"),("R",{"x":"aaa"}))

    def test_reference_equivalence(self):
        defs={"D":"[0-9]+","C":"(?<x>a|ab)","R":"%{D:n:int};%{C}c"}
        graph=compile_rules(defs,["R"])
        root=Lowerer(defs).rule("R")
        for text in (b"12;abc",b"1;ac",b"12;abbc",b"1;",b"bad"):
            expected=independent(root,text)
            self.assertEqual(graph.normalize(text),None if expected is None else ("R",expected))
