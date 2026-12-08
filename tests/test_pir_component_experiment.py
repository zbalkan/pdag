import unittest
from itertools import product

from pir_ir import Budget, candidates
from pir_registry import InterningLowerer
from pir_component_experiment import compile_component, measure, first_full
from search_budget import NormalizationResourceError


class ComponentExperimentTests(unittest.TestCase):
    def test_exact_resumable_streams(self):
        for definitions in (
            {"D":"a|ab","R":"%{D}c%{D}"},
            {"D":"a|ab","R":"%{D}b"},
            {"D":"a|","R":"%{D}%{D}b"},
            {"D":"a|ab","R":"(?>%{D})c"},
            {"D":"a|ab","R":"%{D:x}c%{D:y}"},
            {"D":"(?<x>a|ab)","R":"%{D}c%{D}"},
            {"D":"(?=a)a|ab","R":"%{D}c"},
            {"D":"a|ab","R":"(?:%{D})++c"},
            {"D":"a|ab","E":"%{D}c","R":"%{E}%{E}"},
        ):
            root = InterningLowerer(definitions).rule("R")
            programs = [compile_component(root,reuse=r) for r in (False,True)]
            for n in range(5):
                for chars in product(b"abc",repeat=n):
                    text = bytes(chars)
                    for start in range(n+1):
                        expected = list(candidates(root,text,start,Budget()))
                        for program in programs:
                            self.assertEqual(list(program.candidates(text,start)),
                                             expected,(definitions,text,start))

    def test_component_structure_sharing(self):
        root = InterningLowerer({"D":"(?:ab|ac)(?:xy|xz)",
                                 "R":"%{D}"*32}).rule("R")
        a,b = (compile_component(root,reuse=r) for r in (False,True))
        self.assertLess(measure(b)["nodes"],measure(a)["nodes"])
        self.assertLess(measure(b)["components"],measure(a)["components"])
        text = b"abxy"*32
        self.assertEqual(first_full(a.candidates(text),text),())
        self.assertEqual(first_full(b.candidates(text),text),())

    def test_exhaustion_and_invocation_isolation(self):
        root = InterningLowerer({"D":"a|ab","R":"%{D}c%{D}"}).rule("R")
        program = compile_component(root)
        with self.assertRaises(NormalizationResourceError):
            list(program.candidates(b"abcab",budget=Budget(1)))
        a = program.candidates(b"abcab")
        b = program.candidates(b"aca")
        self.assertEqual(next(a),(4,()))
        self.assertEqual(next(b),(3,()))
        self.assertEqual(next(a),(5,()))
        self.assertEqual(list(a),[])
        self.assertEqual(list(b),[])
