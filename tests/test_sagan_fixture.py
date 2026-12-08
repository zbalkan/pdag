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
        for text in ("rule=tag:x", "rule=:%x:quoted-string%",
                     r"rule=:%x:char-to  :\ x3a%", "rule=:%x:word% %x:word%",
                     "rule=:%%", r"rule=:\:"):
            with self.subTest(rule=text), self.assertRaises(UnsupportedPilot):
                lower(Rule(1, "", text))
