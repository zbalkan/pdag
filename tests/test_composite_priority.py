"""P04 local precedence, including shared branch languages."""
import itertools
import unittest

from grok_rule_compiler import GrokRuleCompiler
from transition_builder import build_prefix_graph, _proof_source, _branch_source


class CompositePriorityTests(unittest.TestCase):
    def rules(self, definitions):
        compiler = GrokRuleCompiler({}, definitions)
        return [compiler.compile_rule(name) for name in definitions]

    def test_strict_inclusion_beats_name_and_override(self):
        rules = self.rules({"A_BROAD": "log (?<b>[0-9]+)",
                            "Z_NARROW": "log (?<n>[0-9])"})
        graph = build_prefix_graph(rules, {("log ", "terminal", "A_BROAD"): 100})
        self.assertEqual(graph.normalize("log 1"), {"n": "1"})
        self.assertEqual(graph.normalize("log 12"), {"b": "12"})

    def test_literal_branch_and_composite(self):
        rules = self.rules({"A_BROAD": "x(?<b>[ab])",
                            "Z_NARROW": "xa"})
        graph = build_prefix_graph(rules, {("x", "terminal", "A_BROAD"): 100})
        self.assertEqual(graph.normalize("xa"), {})
        self.assertEqual(graph.normalize("xb"), {"b": "b"})

    def test_equivalent_languages_keep_extraction(self):
        rules = self.rules({"A": "x(?<a>[ab])", "B": "x(?<b>a|b)"})
        # Alternation disables prefix splitting for B. At root A's
        # literal branch and B's terminal edge are language-equivalent.
        graph = build_prefix_graph(rules)
        self.assertEqual(graph.normalize("xa"), {"a": "a"})
        with self.assertRaises(ValueError):
            build_prefix_graph(rules, {("", "literal", "x"): 1,
                                       ("", "terminal", "B"): 2})

    def test_union_branch_and_deterministic_order(self):
        rules = self.rules({"A": "xa", "B": "xb", "C": "(?<c>x[abc])"})
        for permutation in itertools.permutations(rules):
            graph = build_prefix_graph(permutation,
                                       {("", "terminal", "C"): 100})
            self.assertEqual(graph.normalize("xa"), {})
            self.assertEqual(graph.normalize("xc"), {"c": "xc"})

    def test_unknown_policy_and_override(self):
        rules = self.rules({"A": "x(?<a>.+)", "B": "x(?<b>(?i:a))"})
        self.assertEqual(build_prefix_graph(rules).normalize("xa"), {"a": "a"})
        self.assertEqual(build_prefix_graph(
            rules, {("x", "terminal", "B"): 1}).normalize("xa"), {"b": "a"})
        with self.assertRaises(ValueError):
            build_prefix_graph(rules, {("x", "terminal", "missing"): 1})

    def test_projection_lexical_boundaries(self):
        for source, expected in [
            ("(?<g0>[ab])", "(?:[ab])"),
            ("[](?<g0>](?<g1>a)", "[](?<g0>](?:a)"),
            ("[[:alpha:](?<g0>](?<g1>a)", "[[:alpha:](?<g0>](?:a)"),
            ("(?#(?<g0>)a", "(?#(?<g0>)a"),
            (r"\Q(?<g0>\E", r"\Q(?<g0>\E"),
        ]:
            with self.subTest(source=source):
                self.assertEqual(_proof_source(source), expected)

    def test_contextual_boundary_proof_abstention(self):
        # Outer-boundary removal cannot be assumed for top-level alternation.
        rules = self.rules({"A": r"\ba|b\b", "B": r"\bc\b"})
        self.assertNotEqual(_branch_source([rules[0]], "a"),
                            _branch_source([rules[1]], "b"))
        self.assertTrue(_branch_source([rules[0]], "a").startswith("(?!)#opaque:"))
