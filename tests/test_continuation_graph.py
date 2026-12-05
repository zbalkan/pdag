"""C04 integrated continuation search; independent expected winners."""
import unittest
from concurrent.futures import ThreadPoolExecutor

from continuation_matcher import ContinuationMatcher
from normalization_graph import Edge, GraphBuilder, literal_matcher
from regex_transition import Capture
from search_budget import NormalizationResourceError, SearchBudget


class ContinuationGraphTests(unittest.TestCase):
    def test_candidate_first_not_rule_first(self):
        builder = GraphBuilder()
        middle = builder.add_node()
        a = builder.add_node(rule="A")
        b = builder.add_node(rule="B")
        builder.add_edge(0, Edge(middle, 1, ("motif",),
                                 ContinuationMatcher("(?<v>a*?)", (Capture("v", ("v",)),))))
        builder.add_edge(middle, Edge(a, 2, ("b",), literal_matcher("b")))
        builder.add_edge(middle, Edge(b, 1, ("ab",), literal_matcher("ab")))
        graph = builder.freeze()
        self.assertEqual(graph.normalize_with_rule("ab"), ("B", {"v": ""}))
        self.assertEqual(graph.normalize_with_rule("aab"), ("B", {"v": "a"}))
        self.assertEqual(graph.normalize_with_rule("b"), ("A", {"v": ""}))
        self.assertIsNone(graph.normalize("a"))

    def test_same_endpoint_conflict_and_conversion_backtracking(self):
        builder = GraphBuilder()
        middle = builder.add_node()
        end = builder.add_node(rule="winner")
        builder.add_edge(0, Edge(middle, 1, ("first",),
                                 ContinuationMatcher("(?<v>x)", (Capture("v", ("v",)),))))
        matcher = ContinuationMatcher(
            "(?:(?<bad>y)|(?<conflict>y)|(?<good>y))",
            (Capture("bad", ("bad",), "int"), Capture("conflict", ("v",)),
             Capture("good", ("w",))), terminal=True)
        builder.add_edge(middle, Edge(end, 1, ("alternatives",), matcher))
        graph = builder.freeze()
        self.assertEqual(graph.normalize_with_rule("xy"), ("winner", {"v": "x", "w": "y"}))
        self.assertIsNone(graph.normalize("xz"))

    def test_nullable_child_and_terminal_fallback(self):
        for source, expected in (("(?<v>.*?)", ("extended", {"v": ""})),
                                 ("(?<v>!)", ("short", {}))):
            builder = GraphBuilder()
            parent = builder.add_node(rule="short")
            end = builder.add_node(rule="extended")
            builder.add_edge(0, Edge(parent, 1, ("login",), literal_matcher("login")))
            builder.add_edge(parent, Edge(end, 1, ("child",),
                                          ContinuationMatcher(source, (Capture("v", ("v",)),))))
            self.assertEqual(builder.freeze().normalize_with_rule("login"), expected)

    def test_shared_budgets_and_no_fallback_on_exhaustion(self):
        builder = GraphBuilder()
        parent = builder.add_node(rule="short")
        end = builder.add_node(rule="extended")
        builder.add_edge(0, Edge(parent, 1, ("x",), literal_matcher("x")))
        builder.add_edge(parent, Edge(end, 1, ("empty",), ContinuationMatcher("")))
        graph = builder.freeze()
        for budget in (SearchBudget(max_calls=1), SearchBudget(max_events=1),
                       SearchBudget(max_depth=0)):
            with self.assertRaises(NormalizationResourceError):
                graph.normalize_with_rule("x", budget=budget)
            self.assertEqual(budget.depth, 0)
        budget = SearchBudget()
        self.assertEqual(graph.normalize_with_rule("x", budget=budget), ("extended", {}))
        self.assertEqual((budget.calls, budget.events, budget.depth), (2, 2, 0))

    def test_native_error_does_not_select_lower_priority_rule(self):
        builder = GraphBuilder()
        end = builder.add_node(rule="high")
        fallback = builder.add_node(rule="fallback")
        builder.add_edge(0, Edge(end, 2, ("native",),
                                 ContinuationMatcher("ok|(?:a+)+b", terminal=True)))
        builder.add_edge(0, Edge(fallback, 1, ("fallback",),
                                 ContinuationMatcher(".*", terminal=True)))
        graph = builder.freeze()
        with self.assertRaisesRegex(NormalizationResourceError, "Native PCRE2 match limit"):
            graph.normalize("a"*30)
        self.assertEqual(graph.normalize_with_rule("ok"), ("high", {}))
        self.assertEqual(graph.normalize_with_rule("other"), ("fallback", {}))

    def test_long_literal_path_and_concurrent_graph(self):
        builder = GraphBuilder()
        current = 0
        for _ in range(1500):
            target = builder.add_node()
            builder.add_edge(current, Edge(target, 1, ("x",), literal_matcher("x")))
            current = target
        end = builder.add_node(rule="end")
        builder.add_edge(current, Edge(end, 1, ("tail",),
                                       ContinuationMatcher("(?<v>.)", (Capture("v", ("v",)),))))
        graph = builder.freeze()
        subjects = ["x"*1500 + chr(65+i) for i in range(26)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(graph.normalize, subjects)),
                             [{"v": chr(65+i)} for i in range(26)])
