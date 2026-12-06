"""C02 dependency and loader contracts."""
import tempfile
import unittest
from pathlib import Path

from rule_loader import RuleLoader


class LoaderTests(unittest.TestCase):
    def load_files(self, files):
        with tempfile.TemporaryDirectory() as directory:
            for name, source in files.items():
                Path(directory, name).write_text(source, encoding="utf-8")
            loader = RuleLoader(directory, False)
            result = loader.load()
            self.assertEqual(result, loader.load())
            return loader, result

    def test_order_whitespace_and_shared_dependencies(self):
        loader, (base, complex_) = self.load_files({
            "z": "RULE %{LEFT}%{RIGHT}\nRIGHT %{ATOM}\n",
            "a": "ATOM a  \nLEFT %{ATOM:value}\n",
        })
        self.assertFalse(loader.errors, loader.errors)
        self.assertEqual(base, {"ATOM": "a  ", "RIGHT": "%{ATOM}"})
        self.assertEqual(set(complex_), {"LEFT", "RULE"})
        self.assertEqual(loader.dependency_graph["RULE"], ("LEFT", "RIGHT"))
        self.assertEqual(list(loader.patterns_raw), ["ATOM", "LEFT", "RULE", "RIGHT"])

    def test_invalid_definitions(self):
        for files, message in [
            ({"a": "A a\n", "b": "A a\n"}, "duplicate"),
            ({"a": "A %{MISSING}\n"}, "undefined"),
            ({"a": "A %{A}\n"}, "Cyclic"),
            ({"a": "A %{B}\nB %{A}\n"}, "Cyclic"),
            ({"a": "A\n"}, "malformed"),
            ({"a": "A %{B:}\nB b\n"}, "Invalid Grok"),
            ({"a": "A (?<a{b>x)\n"}, "Invalid extraction field"),
            ({"a": "A (?'a:b'x)\n"}, "Invalid extraction field"),
            ({"a": "A\u00a0a\n"}, "malformed"),
            ({"a": "A \t\n"}, "malformed"),
        ]:
            with self.subTest(files=files):
                loader, result = self.load_files(files)
                self.assertEqual(result, ({}, {}))
                self.assertIn(message, " ".join(loader.errors))

    def test_lexical_islands(self):
        loader, (base, complex_) = self.load_files({
            "a": "A \\Q%{MISSING:field}\\E\nB [%{MISSING}]\nC (?#%{MISSING})x\nD \\%{MISSING}\n"
        })
        self.assertFalse(loader.errors, loader.errors)
        self.assertEqual(set(base), {"A", "B", "C", "D"})
        self.assertFalse(complex_)

    def test_alt_bsux_classification(self):
        loader, (base, complex_) = self.load_files({
            "a": "R " + r"\x{(?<foo>a)}" + "\n"
                 "Q " + r"\Q\x{(?<foo>a)}\E" + "\n"
                 "REF " + r"\x{%{R}}" + "\n",
        })
        self.assertFalse(loader.errors, loader.errors)
        self.assertEqual(set(base), {"Q"})
        self.assertEqual(set(complex_), {"R", "REF"})
        self.assertEqual(loader.dependency_graph["REF"], ("R",))
        loader, result = self.load_files({"a": "R " + r"\x{%{MISSING}}" + "\n"})
        self.assertEqual(result, ({}, {}))
        self.assertIn("undefined reference MISSING", " ".join(loader.errors))

    def test_expansion_limits(self):
        for source in (
            "A0 a\n" + "".join(f"A{i} %{{A{i-1}}}\n" for i in range(1, 100)),
            "A0 a\n" + "".join(f"A{i} %{{A{i-1}}}%{{A{i-1}}}\n" for i in range(1, 25)),
        ):
            loader, result = self.load_files({"a": source})
            self.assertEqual(result, ({}, {}))
            self.assertIn("expansion limit", " ".join(loader.errors))

    def test_file_format(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "patterns").write_bytes(
                "\ufeff  # comment\r\n\tATOM\ta\u00a0  \r\nRULE %{ATOM:value}\r".encode("utf-8")
            )
            (root / ".DS_Store").write_bytes(b"\xff")
            (root / ".hidden").mkdir()
            (root / ".hidden" / "invalid").write_bytes(b"\xff")
            loader = RuleLoader(directory, False)
            base, complex_ = loader.load()
            self.assertFalse(loader.errors, loader.errors)
            self.assertEqual(base, {"ATOM": "a\u00a0  "})
            self.assertEqual(complex_, {"RULE": "%{ATOM:value}"})

    def test_public_initialization_reports_loader_errors(self):
        from grok_lognorm import GrokLogNorm
        from motif_registry import InvalidRulebaseError

        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "patterns").write_text("BAD %{MISSING}\n", encoding="utf-8")
            with self.assertLogs(level="ERROR") as logs:
                with self.assertRaisesRegex(InvalidRulebaseError, "undefined reference MISSING"):
                    GrokLogNorm(directory, False, entrypoints=("BAD",))
            self.assertIn("BAD: undefined reference MISSING", "\n".join(logs.output))
            self.assertNotIn("No base patterns found", "\n".join(logs.output))
