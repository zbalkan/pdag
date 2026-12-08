"""Cross-platform source integrity and fixture adapter regressions."""
import unittest

from procedural_pdag import ProceduralPDAG
from sagan_fixture import fixture, lower, Rule, UnsupportedPilot


class SaganFixtureTests(unittest.TestCase):
    def test_pinned_rulebase(self):
        manifest, rules, subjects = fixture()
        self.assertEqual(len(rules), 196)
        self.assertGreater(len(subjects), 100)
        self.assertEqual(manifest["reference"]["tag"], "v2.0.9")
        self.assertEqual(rules[298].prefix, r" %time:time-24hr%,%devserial:char-sep:\x2C%,")
        self.assertEqual(rules[243].prefix, "")
        self.assertEqual(rules[298].tags, "url-log,pattern4")

    def test_golden_pilot(self):
        manifest, rules, _ = fixture()
        for case in manifest["golden"]:
            n = case["line"]
            with self.subTest(line=n, subject=case["subject"]):
                graph = ProceduralPDAG({str(n): lower(rules[n])})
                result = graph.run(case["subject"].encode("ascii"))
                self.assertEqual(None if result is None else result[1], case["record"])

    def test_discard_and_delimiter(self):
        rule = Rule(1, "", r"rule=:x=%-:number%,%name:char-to:\x3b%;")
        graph = ProceduralPDAG({"1": lower(rule)})
        self.assertEqual(graph.run(b"x=42,abc;"), ("1", {"name": "abc"}))

    def test_unqualified_constructs(self):
        for text in ("rule=:%x:ipv6%", "rule=:%x:string-to:x%",
                     r"rule=:%x:char-to  :\ x3a%", "rule=:%x:word% %x:word%",
                     r"rule=:\:"):
            with self.subTest(rule=text), self.assertRaises(UnsupportedPilot):
                lower(Rule(1, "", text))

    def test_literal_percent_and_tags(self):
        rule = Rule(1, "", "rule=tag1,tag2:%%x %y:word%")
        self.assertEqual(rule.tags, "tag1,tag2")
        self.assertEqual(ProceduralPDAG({"1": lower(rule)}).run(b"%x a"),
                         ("1", {"y": "a"}))

    def test_sagan_source_derived_primitives(self):
        from procedural_pdag import Motif, endpoint, Work
        cases = (
            ("char-sep", b",", b",x", 0), ("char-sep", b",", b"", 0),
            ("char-sep", b",", b"abc", 3), ("char-sep", b",", b"a,b", 1),
            ("string-to", b"END", b"aEND", 1),
            ("string-to", b"END", b"END", None),
            ("string-to", b"END", b"ENDxEND", 4),
            ("string-to", b"aaab", b"aaaab", 1),
            ("string-to", b"END", b"aEN", None),
            ("quoted-string", b"", b'""', 2),
            ("quoted-string", b"", b'"a"b', 3),
            ("quoted-string", b"", b'"abc', None),
            ("alpha", b"", b"Abz9", 3), ("alpha", b"", b"9a", None),
            ("date-iso", b"", b"2025-02-31!", 10),
            ("date-iso", b"", b"2025-13-01", None),
            ("date-iso", b"", b"2025-01-00", None),
            ("time-24hr", b"", b"23:59:59x", 8),
            ("time-24hr", b"", b"24:00:00", None),
            ("time-24hr", b"", b"23:59:60", None),
            ("mac48", b"", b"00:11:22:33:44:FFx", 17),
            ("mac48", b"", b"00-11-22-33-44-ff", 17),
            ("mac48", b"", b"00:11-22:33:44:ff", None),
        )
        for kind, arg, subject, expected in cases:
            with self.subTest(kind=kind, subject=subject):
                m = Motif(kind, arg)
                self.assertEqual(endpoint(m, subject, 0, Work()), expected)
                shifted = None if expected is None else expected+1
                self.assertEqual(endpoint(m, b"!" + subject, 1, Work()), shifted)

    def test_extraction_of_empty_field_and_quotes(self):
        rule = Rule(1, "", r"rule=:x=%x:char-sep:\x2c%,%y:quoted-string%")
        graph = ProceduralPDAG({"1": lower(rule)})
        self.assertEqual(graph.run(b'x=,"a"'), ("1", {"x": "", "y": '"a"'}))
