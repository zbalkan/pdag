import unittest

from grok_type_builder import GrokTypeBuilder


class TypeRegistryTests(unittest.TestCase):
    def test_alias_and_repeated_reference(self):
        builder = GrokTypeBuilder({
            "PAIR": "%{ATOM}%{ATOM}", "ALIAS": "%{ATOM}",
            "ATOM": "[ab]", "BROAD": "[a-z]",
        })
        registry = builder.build_registry()
        self.assertEqual(builder.expanded_patterns["PAIR"], "(?:[ab])(?:[ab])")
        self.assertIsNotNone(registry["PAIR"].fullmatch("ab"))
        self.assertIsNone(registry["PAIR"].fullmatch("ac"))
        self.assertEqual(builder.priority_registry["ATOM"],
                         builder.priority_registry["ALIAS"])
        self.assertGreater(builder.priority_registry["ATOM"],
                           builder.priority_registry["BROAD"])

    def test_cycle_and_missing_reference(self):
        for patterns in ({"A": "%{B}", "B": "%{A}"},
                         {"A": "%{MISSING}"},
                         {"A": "%{A}"}):
            with self.subTest(patterns=patterns):
                with self.assertRaises(ValueError):
                    GrokTypeBuilder(patterns).build_registry()

    def test_invalid_regex_rejected_without_partial_publish(self):
        builder = GrokTypeBuilder({"A": "a", "Z": "["})
        with self.assertRaises(ValueError):
            builder.build_registry()
        self.assertEqual(builder.type_registry, {})
        self.assertEqual(builder.priority_registry, {})

    def test_empty_pattern_valid(self):
        builder = GrokTypeBuilder({"EMPTY": ""})
        self.assertIsNotNone(builder.build_registry()["EMPTY"].fullmatch(""))

    def test_reload_recalculates(self):
        builder = GrokTypeBuilder({"A": "a", "B": "a|b"})
        builder.build_registry()
        self.assertGreater(builder.priority_registry["A"], builder.priority_registry["B"])
        builder.patterns_raw["A"] = "a|b|c"
        builder.build_registry()
        self.assertLess(builder.priority_registry["A"], builder.priority_registry["B"])
