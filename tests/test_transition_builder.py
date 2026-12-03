"""P03: compare literal-prefix construction against independent whole rules."""
import unittest

from grok_rule_compiler import GrokRuleCompiler
from transition_builder import build_prefix_graph, split_prefix
from reference_normalizer import CompleteRule
from regex_transition import Capture


class PrefixGraphTests(unittest.TestCase):
    def test_differential(self):
        cases = [
            ("login %{D:user} END", ".*", r"login (?<v>.*) END",
             ("login a END", "login a END END", "login  END", "login a")),
            ("login %{D:user} END", ".*?", r"login (?<v>.*?) END",
             ("login a END", "login a END END", "login  END", "")),
            ("x(?<=x)%{D:user}", "[0-9]+", r"x(?<=x)(?<v>[0-9]+)",
             ("x123", "123", "x", "x123a")),
            ("x%{D:user}", r"\b[0-9]+", r"x(?<v>\b[0-9]+)",
             ("x123", "x", "123")),
            ("ab+%{D:user}", ".", r"ab+(?<v>.)",
             ("abx", "abbx", "ax", "ab")),
            ("ab|%{D:user}", ".", r"ab|(?<v>.)",
             ("ab", "x", "a", "")),
            (r"x\G%{D:user}", ".", r"x\G(?<v>.)",
             ("xy", "x", "")),
            ("x%{D:user}", "(?>a|ab)c", r"x(?<v>(?>a|ab)c)",
             ("xac", "xabc", "x")),
            ("x(?:%{D:user})?", ".", r"x(?:(?<v>.))?",
             ("x", "xy", "xyz", "xé")),
            ("x%{D:user}", "(?i:a)", r"x(?<v>(?i:a))",
             ("xa", "xA", "XA")),
        ]
        for body, motif, expanded, subjects in cases:
            rule = GrokRuleCompiler({"D": motif}, {"R": body}).compile_rule("R")
            graph = build_prefix_graph([rule])
            oracle = CompleteRule(expanded, (Capture("v", ("user",)),))
            for subject in subjects:
                with self.subTest(body=body, motif=motif, subject=subject):
                    match = oracle.first_regex_match(subject)
                    expected = None if match is None else oracle.extract(match)
                    self.assertEqual(graph.normalize(subject), expected)

    def test_shared_prefix_and_distinct_matchers(self):
        compiler = GrokRuleCompiler({"D": "[0-9]+", "W": "[a-z]+"},
                                    {"A": "log %{D:value:int}",
                                     "B": "log %{W:value}"})
        rules = [compiler.compile_rule(name) for name in ("A", "B")]
        graph = build_prefix_graph(rules)
        self.assertEqual(len(graph.nodes), 7)
        self.assertEqual(graph.normalize("log 123"), {"value": 123})
        self.assertEqual(graph.normalize("log abc"), {"value": "abc"})
        self.assertIsNone(graph.normalize("log !"))
        other = build_prefix_graph(reversed(rules))
        def topology(g):
            return [(n.accepting, [(e.target, e.priority, e.order_key)
                                   for e in n.edges]) for n in g.nodes]
        self.assertEqual(topology(graph), topology(other))
        with self.assertRaises(ValueError):
            build_prefix_graph([rules[0], rules[0]])

    def test_boundaries(self):
        for body, expected in [("abc", ("abc", "")), ("ab+c", ("a", "b+c")),
                               ("abc|def", ("", "abc|def")),
                               (r"x\G.", ("", r"x\G.")),
                               ("abc{2}", ("ab", "c{2}")),
                               ("abc(?i)d", ("abc", "(?i)d"))]:
            rule = GrokRuleCompiler({}, {"R": body}).compile_rule("R")
            self.assertEqual(split_prefix(rule), expected)
        rule = GrokRuleCompiler({}, {"R": "abc"}).compile_rule("R")
        self.assertEqual(build_prefix_graph([rule]).normalize("abc"), {})
        self.assertIsNone(build_prefix_graph([rule]).normalize("abcd"))
