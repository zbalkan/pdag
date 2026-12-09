import unittest
from itertools import product

from pir_ir import Budget, candidates
from pir_registry import InterningLowerer
from pir_component_experiment import compile_component, measure


class JoinExperimentTests(unittest.TestCase):
    def test_explicit_choice_exit_preserves_stream(self):
        for definitions in (
            {"D":"a|ab|a","R":"%{D}b%{D}"},
            {"D":"a|","R":"%{D}%{D}"},
            {"D":"(?=a)a|ab","R":"%{D}b"},
            {"D":"a|ab","R":"%{D:x}%{D:y}"},
            {"D":"a|ab","R":"(?>%{D})b"},
            {"D":"a|ab","R":"%{D}c%{D}"},
            {"D":"(?:ab|ac)(?:xy|xz)","R":"%{D}%{D}"},
        ):
            root = InterningLowerer(definitions).rule("R")
            separate = compile_component(root)
            joined = compile_component(root,join=True)
            self.assertLessEqual(measure(joined)["nodes"],measure(separate)["nodes"])
            for n in range(5):
                for chars in product(b"abc",repeat=n):
                    text = bytes(chars)
                    for start in range(n+1):
                        expected = list(candidates(root,text,start,Budget()))
                        self.assertEqual(list(separate.candidates(text,start)),expected)
                        self.assertEqual(list(joined.candidates(text,start)),expected)

    def test_no_cross_path_combinations(self):
        root = InterningLowerer({"R":"(?:ab|cd)e"}).rule("R")
        program = compile_component(root,join=True)
        for text in (b"abe",b"cde"):
            self.assertIn((3,()),list(program.candidates(text)))
        for text in (b"ade",b"cbe"):
            self.assertEqual(list(program.candidates(text)),[])

    def test_join_retains_duplicate_occurrences(self):
        root = InterningLowerer({"R":"a|a"}).rule("R")
        program = compile_component(root,join=True)
        self.assertEqual(measure(program)["nodes"],2)
        self.assertEqual(list(program.candidates(b"a")),[(1,()),(1,())])
