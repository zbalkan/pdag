import unittest
from itertools import product

from pir_ir import Budget
from pir_candidate_graph import matches, Edge, Node
from pir_compiled import compile_rules
from pir_literal_experiment import compact, raw_stream, record_outcome
from search_budget import NormalizationResourceError


class LiteralExperimentTests(unittest.TestCase):
    def test_exact_streams(self):
        definitions = {"A":"ab","B":"abc","C":"abd","D":"ab(?<x>c)d",
                       "E":"ab(?=c)c","F":"ab(?>c|cd)d","G":"ab(?:c|cd)d",
                       "H":"ab[cd]+","I":"ab","J":"ab(?<x>c?)"}
        compiled = compile_rules(definitions,tuple(definitions))
        compressed = compact(compiled.nodes)
        self.assertLess(len(compressed),len(compiled.nodes))
        for n in range(5):
            for chars in product(b"abcd",repeat=n):
                text = bytes(chars)
                for start in range(n+1):
                    for full in (False,True):
                        self.assertEqual(list(raw_stream(compressed,text,start,full=full)),
                                         list(matches(compiled.nodes,text,start,full=full)))

    def test_shared_join_not_crossed(self):
        from pir_ir import Op
        a,b,c = (Op("set",frozenset((x,))) for x in b"abc")
        nodes = (Node((Edge(a,1),Edge(b,1)),()),
                 Node((Edge(c,2),),()),Node((),("R",)))
        self.assertEqual(compact(nodes),nodes)

    def test_terminal_and_capture_boundaries(self):
        compiled = compile_rules({"A":"abc","B":"abcdef","C":"abc(?<x>def)"},
                                 ("A","B","C"))
        compressed = compact(compiled.nodes)
        self.assertEqual([e.motif.value for e in compressed[0].edges],[b"abc"])
        target = compressed[compressed[0].edges[0].target]
        self.assertEqual(target.accepting,("A",))
        self.assertTrue(any(e.motif.kind=="capture" for e in target.edges))
        for text in (b"abc",b"abcdef",b"ab"):
            self.assertEqual(list(raw_stream(compressed,text)),
                             list(matches(compiled.nodes,text)))

    def test_budget_and_recovery(self):
        compiled = compile_rules({"A":"abcdef"},("A",))
        compressed = compact(compiled.nodes)
        with self.assertRaises(NormalizationResourceError):
            list(raw_stream(compressed,b"abcdef",budget=Budget(1)))
        self.assertEqual(list(raw_stream(compressed,b"abcdef")),[("A",6,())])
        self.assertEqual(list(raw_stream(compressed,b"abcxef")),[])

    def test_integrated_failure_reuse(self):
        compiled = compile_rules({"A":"prefix-(?:a|aa)(?:a|aa)b-suffix"},("A",))
        compressed = compact(compiled.nodes)
        for text in (b"prefix-aaab-suffix",b"prefix-aaaa!-suffix"):
            baseline = record_outcome(compiled,compiled.nodes,text)
            for nodes in (compiled.nodes,compressed):
                result = record_outcome(compiled,nodes,text,reuse=True)
                self.assertEqual(result["status"],baseline["status"])
                self.assertEqual(result["result"],baseline["result"])
