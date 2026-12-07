"""REG05: graph continuation, terminal and candidate-order regressions."""
from itertools import product
import unittest

from pir_candidate_graph import compile_paths, fullmatch, matches
from pir_ir import Lowerer, Budget, candidates, fullmatch as reference
from pir_registry import InterningLowerer
from pir_ir_differential import matrix
from search_budget import NormalizationResourceError


def path(op, priority=0):
    # Only the outer sequence of a single expression is decomposed.
    # No flattening inside choices, captures or other composites.
    parts = op.children if op.kind == "sequence" else (op,)
    return tuple((priority, child) for child in parts)


class CandidateGraphTests(unittest.TestCase):
    def test_shared_descriptors_independent_paths(self):
        lowerer = InterningLowerer({"A":"A","B":"B","X":"X","C":"C","D":"D","Y":"Y"})
        a,b,x,c,d,y = (lowerer.rule(n) for n in ("A","B","X","C","D","Y"))
        graph = compile_paths({
            "A": ((0,a),),
            "AXC": ((0,a),(0,x),(0,c)),
            "BXD": ((0,b),(0,x),(0,d)),
            "AXY": ((0,a),(0,x),(0,y)),
            "BXY": ((0,b),(0,x),(0,y)),
        })
        for subject in (b"A",b"AXC",b"BXD",b"AXY",b"BXY"):
            self.assertEqual(fullmatch(graph,subject),(subject.decode(),()))
        for subject in (b"AXD",b"BXC",b"AX",b"",b"AB"):
            self.assertIsNone(fullmatch(graph,subject))
        self.assertEqual(len(graph),9)
        self.assertEqual(sum(e.motif is x for n in graph for e in n.edges),2)

    def test_resumes_component_candidates(self):
        op = InterningLowerer({"C":"(?<x>a|ab)","R":"%{C}c"}).rule("R")
        graph = compile_paths({"R":path(op)})
        self.assertEqual(fullmatch(graph,b"abc"),("R",(((0,"x","string"),0,2),)))
        self.assertEqual(fullmatch(graph,b"ac"),("R",(((0,"x","string"),0,1),)))
        self.assertIsNone(fullmatch(graph,b"abbc"))

    def test_edge_major_not_candidate_major(self):
        lowerer = InterningLowerer({"D":"[0-9]+","A":"%{D:x}23","B":"%{D:y}3"})
        a,b = lowerer.rule("A"),lowerer.rule("B")
        self.assertIs(a.children[0].children[0],b.children[0].children[0])
        graph = compile_paths({"B":path(b,1),"A":path(a,0)})
        self.assertEqual(fullmatch(graph,b"123"),("A",(((0,"x","string"),0,1),)))
        reverse = compile_paths({"A":path(a,1),"B":path(b,0)})
        self.assertEqual(fullmatch(reverse,b"123"),("B",(((1,"y","string"),0,2),)))

    def test_partial_terminals_and_same_endpoint_captures(self):
        lowerer = InterningLowerer({"A":"a","B":"b","C":"(?<x>a)|(?<y>a)"})
        a,b,c = (lowerer.rule(n) for n in ("A","B","C"))
        graph = compile_paths({"A":((0,a),),"AB":((0,a),(0,b))})
        self.assertEqual(list(matches(graph,b"!ab",1,full=False)),
                         [("AB",3,()),("A",2,())])
        graph = compile_paths({"C":path(c)})
        self.assertEqual(list(matches(graph,b"a")),[
            ("C",1,(((0,"x","string"),0,1),)),
            ("C",1,(((1,"y","string"),0,1),))])

    def test_empty_and_budget_recovery(self):
        lowerer = InterningLowerer({"E":"", "R":"(?<x>a*)"})
        e,r = lowerer.rule("E"),lowerer.rule("R")
        graph = compile_paths({"E":path(e),"R":path(r)})
        self.assertEqual(fullmatch(graph,b""),("R",(((0,"x","string"),0,0),)))
        with self.assertRaises(NormalizationResourceError):
            fullmatch(graph,b"aaa",Budget(1))
        self.assertEqual(fullmatch(graph,b"aaa"),("R",(((0,"x","string"),0,3),)))
        with self.assertRaises(ValueError):
            list(matches(graph,b"a",-1))

    def test_exhaustive_ordered_candidate_stream(self):
        for source in ("(?<x>a|ab)c?", "(?<x>a*)(?<y>a*)", "(?<x>a|)(?<y>b*)",
                       "(?<x>a)|(?<y>a)", "(?<x>a*?)a?", ""):
            op = Lowerer({"R":source}).rule("R")
            graph = compile_paths({"R":path(op)})
            for size in range(5):
                for chars in product(b"abc",repeat=size):
                    subject = bytes(chars)
                    expected = [("R",end,tuple(sorted(raw)))
                                for end,raw in candidates(op,subject,0,Budget())]
                    self.assertEqual(list(matches(graph,subject,full=False)),expected,
                                     (source,subject))

    def test_single_rule_matrix(self):
        sources,subjects = matrix()
        for source in sources:
            op = InterningLowerer({"R":source}).rule("R")
            control = Lowerer({"R":source}).rule("R")
            graph = compile_paths({"R":path(op)})
            for subject in subjects:
                expected = reference(control,subject)
                self.assertEqual(fullmatch(graph,subject),
                                 None if expected is None else ("R",expected),
                                 (source,subject))
