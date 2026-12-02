"""Baseline contracts retained from main; run with PYTHONPATH=src."""
import tempfile
import unittest
from pathlib import Path

import pcre2
from rule_loader import RuleLoader


class BaselineTests(unittest.TestCase):
    def test_pcre2_public_matching_api(self):
        pattern = pcre2.compile(r"\b\w+\b", jit=True)
        self.assertEqual(pattern.match(" abc", 1).span(), (1, 4))
        self.assertIsNone(pattern.match("xabc", 1))
        self.assertEqual(pattern.fullmatch("abc").group(0), "abc")
        self.assertEqual(pcre2.compile("(a)").groups, 1)

    def test_existing_classifier(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "test.patterns").write_text(
                "ATOM [a-z]+\nALIAS %{ATOM}\nRULE %{ALIAS:value}\n"
                "RULE_ALIAS %{RULE}\n", encoding="utf-8"
            )
            loader = RuleLoader(directory, False)
            base, complex_rules = loader.load()
            self.assertFalse(loader.errors)
            self.assertEqual(set(base), {"ATOM", "ALIAS"})
            self.assertEqual(set(complex_rules), {"RULE", "RULE_ALIAS"})


    def test_native_named_captures_are_complex(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "test.patterns").write_text(
                "RAILS (?<[rails][controller][class]>[^#]+)#"
                "(?<[rails][controller][action]>\\w+)\n"
                "ALIAS %{RAILS}\n"
                "NAMED (?<field>a)\n"
                "PYTHON (?P<field>a)\n"
                "QUOTED (?'field'a)\n"
                "LOOKBEHIND (?<=a)b\n"
                "ESCAPED \\(\\?<field>a\\)\n"
                "CLASS [(?<field>)]\n", encoding="utf-8"
            )
            loader = RuleLoader(directory, False)
            base, complex_rules = loader.load()
            self.assertFalse(loader.errors)
            self.assertEqual(set(base), {"LOOKBEHIND", "ESCAPED", "CLASS"})
            self.assertEqual(set(complex_rules),
                             {"RAILS", "ALIAS", "NAMED", "PYTHON", "QUOTED"})


if __name__ == "__main__":
    unittest.main()
