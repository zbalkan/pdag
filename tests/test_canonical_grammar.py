"""Canonical grammar: qualify compilation and complete-rule extraction only.

The fixture's combined-rule winners and structural assertions are separate
C05-C07 gates. Whole-rule eligibility is not a traversal oracle.
"""
import json
from pathlib import Path
import re
import tempfile
import unittest

from grok_rule_compiler import GrokRuleCompiler
from reference_normalizer import CompleteRule
from regex_transition import Capture
from rule_loader import RuleLoader


FIXTURE = Path(__file__).parent / "fixtures" / "canonical_pdag" / "normalization-grammar.json"
DATA = json.loads(FIXTURE.read_text(encoding="utf-8"))

# Deliberately restricted to the authored fixture grammar. No production
# compiler helpers: its definitions contain neither quoted Grok tokens nor
# named capture-like text inside character classes.
TOKEN = re.compile(r"%\{([A-Za-z0-9_]+)(?::([^}:]+)(?::([^}:]+))?)?\}"
                   r"|\(\?<([A-Za-z0-9_]+)>")


def independent_rule(definitions, name):
    captures = []

    def opener(field, conversion):
        path = tuple(re.findall(r"\[([^\[\]]+)\]", field)) if field.startswith("[") else (field,)
        group = f"ref{len(captures)}"
        captures.append(Capture(group, path, conversion))
        return f"(?<{group}>"

    def expand(current, active):
        if current in active or current not in definitions:
            raise ValueError(f"Invalid reference: {current}")

        def substitute(match):
            motif, field, conversion, native = match.groups()
            if native is not None:
                return opener(native, None)
            prefix = "(?:" if field is None else opener(field, conversion)
            return prefix + expand(motif, (*active, current)) + ")"

        return TOKEN.sub(substitute, definitions[current])

    return CompleteRule(expand(name, ()), tuple(captures), jit=False)


def record_key(record):
    # JSON's numeric representations distinguish integral floats from ints.
    return json.dumps(record, sort_keys=True, ensure_ascii=False, allow_nan=False)


class CanonicalGrammarTests(unittest.TestCase):
    def test_inventory(self):
        groups = DATA["groups"]
        cases = [case for group in groups for case in group["cases"]]
        self.assertEqual(len(groups), 13)
        self.assertEqual(sum(len(g["rules"]) for g in groups), 34)
        self.assertEqual(len(cases), 81)
        self.assertEqual(len({case["id"] for case in cases}), len(cases))
        self.assertEqual(sum(c["expected_rule"] is not None for c in cases), 48)
        self.assertEqual(sum(len(c["eligible_rules"]) > 1 for c in cases), 5)
        self.assertEqual(len(DATA["invalid_grammars"]), 3)
        for group in groups:
            for case in group["cases"]:
                with self.subTest(case=case["id"]):
                    eligible = case["eligible_rules"]
                    self.assertEqual(len(set(eligible)), len(eligible))
                    self.assertLessEqual(set(eligible), set(group["rules"]))
                    if case["expected_rule"] is None:
                        self.assertEqual(eligible, [])
                        self.assertIsNone(case["expected_record"])
                    else:
                        self.assertIn(case["expected_rule"], eligible)
                        self.assertIsInstance(case["expected_record"], dict)

    def test_isolated_eligibility_and_extraction(self):
        for group in DATA["groups"]:
            reusable = DATA["common_definitions"] | group["definitions"]
            definitions = reusable | group["rules"]
            reference = {name: independent_rule(definitions, name)
                         for name in group["rules"]}
            # Explicit entrypoints, including literal-only rules; definitions
            # with inner captures are not automatically entrypoints.
            compiler = GrokRuleCompiler(reusable, group["rules"])
            compiled = {name: compiler.compile_rule(name, jit=False)
                        for name in group["rules"]}
            expanded = {name: CompleteRule(rule.source, rule.captures, jit=False)
                        for name, rule in compiled.items()}
            for case in group["cases"]:
                with self.subTest(case=case["id"]):
                    subject = case["subject"]
                    expected = {name: record for name, oracle in reference.items()
                                if (record := oracle.first_valid_record(subject)) is not None}
                    actual = {name: record for name, oracle in expanded.items()
                              if (record := oracle.first_valid_record(subject)) is not None}
                    self.assertEqual(sorted(expected), sorted(case["eligible_rules"]))
                    self.assertEqual(record_key(actual), record_key(expected))
                    winner = case["expected_rule"]
                    if winner is not None:
                        self.assertEqual(record_key(expected[winner]),
                                         record_key(case["expected_record"]))

    def test_invalid_grammars(self):
        for group in DATA["invalid_grammars"]:
            reusable = DATA["common_definitions"] | group["definitions"]
            compiler = GrokRuleCompiler(reusable, group["rules"])
            with self.subTest(grammar=group["id"]):
                with self.assertRaises(ValueError):
                    for name in group["rules"]:
                        compiler.compile_rule(name, jit=False)

    def test_invalid_grammar_loader_boundary(self):
        for group in DATA["invalid_grammars"]:
            definitions = DATA["common_definitions"] | group["definitions"] | group["rules"]
            with self.subTest(grammar=group["id"]), tempfile.TemporaryDirectory() as directory:
                Path(directory, "fixture.patterns").write_text(
                    "".join(f"{name} {body}\n" for name, body in definitions.items()),
                    encoding="utf-8"
                )
                loader = RuleLoader(directory, False)
                base, complex_ = loader.load()
                if group["id"] == "I03_BAD_REGEX":
                    # Loading validates dependencies and fields, not complete regex syntax.
                    self.assertFalse(loader.errors, loader.errors)
                    self.assertEqual(base | complex_, definitions)
                    with self.assertRaises(ValueError):
                        GrokRuleCompiler(base, complex_).compile_rule("BAD", jit=False)
                else:
                    self.assertEqual((base, complex_), ({}, {}))
                    expected = "undefined" if group["id"] == "I01_UNDEFINED" else "Cyclic"
                    self.assertIn(expected, " ".join(loader.errors))
