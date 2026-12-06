"""C08 public interface and demonstration qualification."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import tempfile
import unittest

from grok_lognorm import GrokLogNorm
from main import main
from motif_registry import InvalidRulebaseError
from search_budget import NormalizationResourceError
from test_canonical_grammar import record_key
from test_integrated_normalization import ROOT, ENTRYPOINTS, cases


class PublicRuntimeTests(unittest.TestCase):
    def write_patterns(self, directory, source):
        Path(directory, "patterns").write_text(source, encoding="utf-8")

    def test_explicit_selection_and_typed_records(self):
        with tempfile.TemporaryDirectory() as directory:
            self.write_patterns(directory,
                "ATOM [a-z]+\nINT [0-9]+\n"
                "RULE id=%{INT:[event][id]:int}:%{ATOM:value}\n"
                "HIDDEN %{ATOM:other}\nEMPTY a?\nLITERAL done\n")
            engine = GrokLogNorm(directory, False, entrypoints=("RULE", "EMPTY", "LITERAL"))
            self.assertTrue(engine.is_ready())
            self.assertEqual(record_key(engine.normalize("id=42:alice")),
                             record_key({"event": {"id": 42}, "value": "alice"}))
            self.assertEqual(engine.normalize(""), {})
            self.assertEqual(engine.normalize("done"), {})
            self.assertIsNone(engine.normalize("alice"))
            self.assertIsNone(engine.normalize("id=x:alice"))
            self.assertIsNone(engine.normalize("id=42:alice "))
            only_literal = GrokLogNorm(directory, entrypoints=("LITERAL",))
            self.assertEqual(only_literal.normalize("done"), {})
            self.assertIsNone(only_literal.normalize("a"))
            # A capture-free registry is legal, independent of entrypoint role.
            self.write_patterns(directory, "LITERAL done\n")
            self.assertEqual(GrokLogNorm(directory, entrypoints=("LITERAL",)).normalize("done"), {})

    def test_absent_and_participating_empty_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            self.write_patterns(directory, "ATOM a*\nR %{ATOM:present}(?:x%{ATOM:optional})?\n")
            engine = GrokLogNorm(directory, entrypoints=("R",))
            self.assertEqual(engine.normalize(""), {"present": ""})
            self.assertEqual(engine.normalize("x"), {"present": "", "optional": ""})
            self.assertIsNone(engine.normalize("b"))

    def test_administrative_preference(self):
        with tempfile.TemporaryDirectory() as directory:
            self.write_patterns(directory,
                "HEX [0-9A-Fa-f]+\nFLOAT [0-9]+(?:\\.[0-9]+)?\n"
                "A value %{HEX:hex}\nB value %{FLOAT:float:float}\n")
            engine = GrokLogNorm(directory, entrypoints=("A", "B"),
                                 overrides={"FLOAT": 10, "HEX": 0})
            self.assertEqual(record_key(engine.normalize("value 123")), record_key({"float": 123.0}))
            self.assertEqual(engine.normalize("value 1a3"), {"hex": "1a3"})

    def test_invalid_configuration_is_not_no_match(self):
        with tempfile.TemporaryDirectory() as directory:
            self.write_patterns(directory, "A a\nB b\n")
            with self.assertRaises(TypeError):
                GrokLogNorm(directory)
            for entrypoints, reason in (((), "At least one"), ("A", "not a string"),
                                        (("MISSING",), "unknown"), (("A", "A"), "Duplicate")):
                with self.subTest(entrypoints=entrypoints):
                    with self.assertRaisesRegex(InvalidRulebaseError, reason):
                        GrokLogNorm(directory, entrypoints=entrypoints)
            with self.assertRaisesRegex(InvalidRulebaseError, "unknown motif"):
                GrokLogNorm(directory, entrypoints=("A",), overrides={"MISSING": 1})
            self.write_patterns(directory, "BAD (\n")
            with self.assertRaisesRegex(InvalidRulebaseError, "Cannot compile"):
                GrokLogNorm(directory, entrypoints=("BAD",))
            with self.assertRaisesRegex(InvalidRulebaseError, "Pattern directory not found"):
                GrokLogNorm(str(Path(directory, "missing")), entrypoints=("A",))

    def test_resource_error_propagates_and_recovers(self):
        with tempfile.TemporaryDirectory() as directory:
            self.write_patterns(directory, "INT [0-9]+\nR %{INT:n:int}\n")
            engine = GrokLogNorm(directory, entrypoints=("R",))
            with self.assertRaisesRegex(NormalizationResourceError, "640 decimal digits"):
                engine.normalize("9" * 641)
            self.assertEqual(engine.normalize("42"), {"n": 42})
            self.assertIsNone(engine.normalize("x"))

    def test_public_corpus_contract(self):
        engine = GrokLogNorm(str(ROOT / "patterns"), False, entrypoints=ENTRYPOINTS)
        for label, subject, expected in cases():
            with self.subTest(case=label):
                self.assertEqual(record_key(engine.normalize(subject)),
                                 record_key(None if expected is None else expected[1]))

    def test_demo_requires_entrypoints_and_preserves_input(self):
        with tempfile.TemporaryDirectory() as directory:
            patterns = Path(directory, "patterns")
            logs = Path(directory, "logs")
            patterns.mkdir()
            logs.mkdir()
            self.write_patterns(patterns, "R [ ]a[ ]\nOTHER b\n")
            Path(logs, "sample").write_text("# comment\n a \nb\n", encoding="utf-8")
            output = io.StringIO()
            args = ["--patterns", str(patterns), "--samples", str(logs), "R"]
            with redirect_stdout(output):
                self.assertEqual(main(args), 0)
            self.assertEqual(output.getvalue().splitlines(), ["[OK] {}", "[ERR] Unmatched: b"])
            with self.assertRaises(SystemExit) as exc:
                main([])
            self.assertEqual(exc.exception.code, 2)
            self.assertEqual(main(args[:-1] + ["MISSING"]), 1)
