import unittest

from reference_normalizer import CompleteRule, matching_rules
from regex_transition import Capture, NormalizationResourceError


class CompleteRuleTests(unittest.TestCase):
    def test_full_consumption_and_literals(self):
        rule = CompleteRule(r"login (?<user>\w+) from (?<port>[0-9]+)",
                            (Capture("user", ("user",)),
                             Capture("port", ("source", "port"), "int")))
        self.assertEqual(rule.first_valid_record("login alice from 443"),
                         {"user": "alice", "source": {"port": 443}})
        for text in ("login alice 443", " login alice from 443",
                     "login alice from 443 trailing", "login  alice from 443"):
            self.assertIsNone(rule.first_regex_match(text))
            self.assertIsNone(rule.first_valid_record(text))

    def test_greedy_lazy_and_adjacent_fields(self):
        for jit in (False, True):
            for motif in (".*", ".*?"):
                with self.subTest(jit=jit, motif=motif):
                    rule = CompleteRule("(?<message>" + motif + ") END",
                                        (Capture("message", ("message",)),), jit=jit)
                    self.assertEqual(rule.first_valid_record("connection failed END"),
                                     {"message": "connection failed"})
            rule = CompleteRule(r"(?<first>[0-9]+)(?<second>[0-9]+)",
                                (Capture("first", ("first",), "int"),
                                 Capture("second", ("second",), "int")), jit=jit)
            self.assertEqual(rule.first_valid_record("1234"), {"first": 123, "second": 4})

    def test_conversion_requires_alternative_capture_assignment(self):
        for jit in (False, True):
            with self.subTest(jit=jit):
                rule = CompleteRule(r"(?<number>.*?)(?<rest>.*)",
                                    (Capture("number", ("number",), "int"),
                                     Capture("rest", ("rest",))), jit=jit)
                first = rule.first_regex_match("12abc")
                self.assertIsNotNone(first)
                self.assertEqual(first.group("number"), "")
                self.assertIsNone(rule.extract(first))
                self.assertEqual(rule.first_valid_record("12abc"),
                                 {"number": 1, "rest": "2abc"})
                self.assertIsNone(rule.first_valid_record("abc"))

    def test_conflict_requires_alternative_capture_assignment(self):
        for jit in (False, True):
            rule = CompleteRule(r"(?<left>a+)(?<right>a+)",
                                (Capture("left", ("value",)),
                                 Capture("right", ("value",))), jit=jit)
            first = rule.first_regex_match("aaaa")
            self.assertEqual(first.group("left"), "aaa")
            self.assertIsNone(rule.extract(first))
            self.assertEqual(rule.first_valid_record("aaaa"), {"value": "aa"})
            self.assertIsNone(rule.first_valid_record("aaa"))

    def test_optional_empty_unicode_and_lookbehind(self):
        for jit in (False, True):
            rule = CompleteRule(r"(?:(?<optional>a):)?é(?<=é)(?<value>β)(?<empty>.*)",
                                (Capture("optional", ("optional",)),
                                 Capture("value", ("nested", "value")),
                                 Capture("empty", ("empty",))), jit=jit)
            self.assertEqual(rule.first_valid_record("éβ"),
                             {"nested": {"value": "β"}, "empty": ""})
            self.assertEqual(rule.first_valid_record("a:éβ"),
                             {"optional": "a", "nested": {"value": "β"}, "empty": ""})

    def test_top_level_alternation_cannot_bypass_validation(self):
        rule = CompleteRule(r"(?<bad>a)|(?<good>a)",
                            (Capture("bad", ("value",), "int"),
                             Capture("good", ("value",))))
        first = rule.first_regex_match("a")
        self.assertIsNotNone(first)
        self.assertIsNone(rule.extract(first))
        self.assertEqual(rule.first_valid_record("a"), {"value": "a"})

    def test_shape_and_type_conflicts(self):
        rule = CompleteRule(r"(?<a>1)(?<b>1)",
                            (Capture("a", ("value",)),
                             Capture("b", ("value", "nested"))))
        self.assertIsNone(rule.first_valid_record("11"))
        rule = CompleteRule(r"(?<a>1)(?<b>1)",
                            (Capture("a", ("value",)),
                             Capture("b", ("value",), "int")))
        self.assertIsNone(rule.first_valid_record("11"))

    def test_all_matching_rules_and_empty_records(self):
        rules = {"specific": CompleteRule(r"(?<x>a)", (Capture("x", ("value",)),)),
                 "broad": CompleteRule(r".*"),
                 "unmatched": CompleteRule(r"z")}
        self.assertEqual(dict(matching_rules(rules, "a")),
                         {"broad": {}, "specific": {"value": "a"}})
        self.assertEqual(CompleteRule("").first_valid_record(""), {})

    def test_bad_metadata_and_unsupported_instrumentation(self):
        for capture in (Capture("missing", ("x",)), Capture("x", ()),
                        Capture("x", ("x",), "unknown")):
            with self.subTest(capture=capture), self.assertRaises(ValueError):
                CompleteRule(r"(?<x>a)", (capture,))
        # The textual reference remains available, but the control verb could
        # bypass an appended validation callout, so extraction mode abstains.
        rule = CompleteRule(r"a(*ACCEPT)")
        self.assertIsNotNone(rule.first_regex_match("a"))
        with self.assertRaises(ValueError):
            rule.first_valid_record("a")

    def test_integer_resource_error_propagates(self):
        for jit in (False, True):
            with self.subTest(jit=jit):
                rule = CompleteRule(r"(?<value>[0-9]+)",
                                    (Capture("value", ("value",), "int"),), jit=jit)
                with self.assertRaises(NormalizationResourceError):
                    rule.first_valid_record("9" * 641)
                self.assertEqual(rule.first_valid_record("42"), {"value": 42})
