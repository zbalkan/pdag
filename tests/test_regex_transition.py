import os
import subprocess
import sys
import unittest

from normalization_graph import Edge, GraphBuilder, literal_matcher
from regex_transition import Capture, NormalizationResourceError, convert, terminal_regex_matcher


class CompositeTests(unittest.TestCase):
    def test_greedy_and_lazy_with_delimiter(self):
        for motif in (".*", ".*?"):
            with self.subTest(motif=motif):
                matcher = terminal_regex_matcher(
                    "(?<value>" + motif + "):tail", (Capture("value", ("value",)),)
                )
                builder = GraphBuilder()
                end = builder.add_node(rule="end")
                builder.add_edge(0, Edge(end, 1, ("composite",), matcher))
                self.assertEqual(builder.freeze().normalize("abc:tail"), {"value": "abc"})

    def test_original_subject_context(self):
        builder = GraphBuilder()
        suffix = builder.add_node()
        end = builder.add_node(rule="end")
        builder.add_edge(0, Edge(suffix, 1, ("literal",), literal_matcher("x")))
        builder.add_edge(suffix, Edge(end, 1, ("lookbehind",),
                                     terminal_regex_matcher(r"(?<=x)(?<word>abc)",
                                                            (Capture("word", ("word",)),))))
        self.assertEqual(builder.freeze().normalize("xabc"), {"word": "abc"})
        builder = GraphBuilder()
        suffix = builder.add_node()
        end = builder.add_node(rule="end")
        builder.add_edge(0, Edge(suffix, 1, ("literal",), literal_matcher("x")))
        builder.add_edge(suffix, Edge(end, 1, ("word",),
                                     terminal_regex_matcher(r"\b\w+\b")))
        self.assertIsNone(builder.freeze().normalize("xabc"))

    def test_conversion_failure_allows_alternative(self):
        builder = GraphBuilder()
        end = builder.add_node(rule="end")
        for priority, conversion in ((2, "int"), (1, "string")):
            matcher = terminal_regex_matcher(
                "(?<value>.+)", (Capture("value", ("source", "port"), conversion),)
            )
            builder.add_edge(0, Edge(end, priority, (conversion,), matcher))
        graph = builder.freeze()
        self.assertEqual(graph.normalize("443"), {"source": {"port": 443}})
        self.assertEqual(graph.normalize("abc"), {"source": {"port": "abc"}})

    def test_optional_and_empty_capture(self):
        matcher = terminal_regex_matcher(
            r"(?:(?<optional>a):)?(?<empty>.*)",
            (Capture("optional", ("optional",)), Capture("empty", ("empty",)))
        )
        self.assertEqual(list(matcher("", 0))[0].assignments, ((("empty",), ""),))
        self.assertEqual(dict(list(matcher("a:", 0))[0].assignments),
                         {("optional",): "a", ("empty",): ""})

    def test_bad_capture_configuration(self):
        with self.assertRaises(ValueError):
            terminal_regex_matcher("a", (Capture("missing", ("x",)),))
        with self.assertRaises(ValueError):
            terminal_regex_matcher("(?<x>a)", (Capture("x", ("x",), "bad"),))

    def test_integer_resource_limit_is_not_candidate_rejection(self):
        builder = GraphBuilder()
        end = builder.add_node(rule="end")
        for priority, conversion in ((2, "int"), (1, "string")):
            matcher = terminal_regex_matcher(
                "(?<value>.+)", (Capture("value", ("value",), conversion),)
            )
            builder.add_edge(0, Edge(end, priority, (conversion,), matcher))
        graph = builder.freeze()
        for sign in ("", "+", "-"):
            with self.subTest(sign=sign):
                self.assertEqual(graph.normalize(sign + "9" * 640),
                                 {"value": int(sign + "9" * 640)})
                for digits in (641, 5000):
                    with self.assertRaises(NormalizationResourceError):
                        graph.normalize(sign + "9" * digits)
        self.assertEqual(graph.normalize("invalid"), {"value": "invalid"})
        self.assertEqual(graph.normalize("42"), {"value": 42})
        with self.assertRaises(ValueError):
            convert("9" * 641 + "x", "int")

    def test_integer_limit_independent_of_host_configuration(self):
        script = """
import sys
from regex_transition import convert, NormalizationResourceError
assert sys.get_int_max_str_digits() == int(sys.argv[1])
assert convert("-" + "9" * 640, "int") == -(10 ** 640 - 1)
try:
    convert("0" * 641, "int")
except NormalizationResourceError:
    pass
else:
    raise AssertionError("Resource limit not enforced")
"""
        for limit in ("0", "640", "4300"):
            with self.subTest(limit=limit):
                subprocess.run([sys.executable, "-c", script, limit],
                               env=dict(os.environ, PYTHONINTMAXSTRDIGITS=limit),
                               check=True, capture_output=True, text=True)
