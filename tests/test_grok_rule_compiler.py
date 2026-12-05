"""Compare independently expanded reference rules with compiler output."""
from pathlib import Path
import unittest

import pcre2

from grok_rule_compiler import GrokRuleCompiler
from reference_normalizer import CompleteRule
from regex_transition import Capture, terminal_regex_matcher
from normalization_graph import materialize
from rule_loader import RuleLoader


ROOT = Path(__file__).resolve().parents[1]


def first_record(compiled, text):
    match = compiled.pattern.fullmatch(text)
    if match is None:
        return None
    # Use the independent reference extractor, not the compiler's expansion.
    return CompleteRule(compiled.source, compiled.captures).extract(match)


class GrokCompilerTests(unittest.TestCase):
    def assert_differential(self, compiler, name, reference, cases):
        for jit in (False, True):
            compiled = compiler.compile_rule(name, jit=jit)
            for text in cases:
                with self.subTest(rule=name, jit=jit, text=text):
                    expected = reference.first_regex_match(text)
                    actual = compiled.pattern.fullmatch(text)
                    self.assertEqual(actual is None, expected is None)
                    if expected is not None:
                        self.assertEqual(first_record(compiled, text),
                                         reference.extract(expected))
                    # Compare extraction-sensitive candidates as well; this
                    # exercises the expansion, not a production retry mechanism.
                    expanded = CompleteRule(compiled.source, compiled.captures, jit=jit)
                    self.assertEqual(expanded.first_valid_record(text),
                                     reference.first_valid_record(text))

    def test_literal_and_operator_preservation(self):
        compiler = GrokRuleCompiler({"WORD": r"\w+", "INT": r"[0-9]+"},
                                    {"RULE": r"login %{WORD:user} from %{INT:[source][port]:int}"})
        reference = CompleteRule(r"login (?<u>\w+) from (?<p>[0-9]+)",
                                 (Capture("u", ("user",)), Capture("p", ("source", "port"), "int")))
        self.assert_differential(compiler, "RULE", reference,
                                 ("login alice from 443", "login alice 443",
                                  "login  alice from 443", "login alice from 443 ", ""))
        self.assertEqual(first_record(compiler.compile_rule("RULE"), "login alice from 443"),
                         {"user": "alice", "source": {"port": 443}})

    def test_nested_alias_and_unnamed_references(self):
        compiler = GrokRuleCompiler({"ATOM": r"a|b", "ALIAS": "%{ATOM}"},
                                    {"INNER": "%{ALIAS:value}", "RULE": "(?:%{INNER}:)?%{ATOM}"})
        reference = CompleteRule(r"(?:(?<v>(?:a|b)):)?(?:a|b)", (Capture("v", ("value",)),))
        self.assert_differential(compiler, "RULE", reference, ("a:b", "a", "b:b", "a:", "c"))

    def test_greedy_lazy_and_context(self):
        for motif in (".*", ".*?"):
            compiler = GrokRuleCompiler({"DATA": motif, "INT": "[0-9]+"},
                                        {"RULE": r"x(?<=x)%{DATA:message} END",
                                         "ADJ": "%{INT:first:int}%{INT:second:int}"})
            self.assert_differential(compiler, "RULE",
                                     CompleteRule("x(?<=x)(?<m>" + motif + ") END",
                                                  (Capture("m", ("message",)),)),
                                     ("xconnection failed END", "x END", "connection failed END"))
            self.assert_differential(compiler, "ADJ",
                                     CompleteRule(r"(?<a>[0-9]+)(?<b>[0-9]+)",
                                                  (Capture("a", ("first",), "int"),
                                                   Capture("b", ("second",), "int"))),
                                     ("1234", "1", "12", "x"))

    def test_native_ecs_names_and_repeated_occurrences(self):
        compiler = GrokRuleCompiler({"ATOM": "[ab]"},
                                    {"INNER": r"(?<[nested][value]>%{ATOM})",
                                     "RULE": r"%{INNER}:%{INNER}:(?P<other>x)(?'last'y)"})
        reference = CompleteRule(r"(?<a>[ab]):(?<b>[ab]):(?<c>x)(?<d>y)",
                                 (Capture("a", ("nested", "value")),
                                  Capture("b", ("nested", "value")),
                                  Capture("c", ("other",)), Capture("d", ("last",))))
        self.assert_differential(compiler, "RULE", reference, ("a:a:xy", "a:b:xy", "b:b:xy", ""))
        compiled = compiler.compile_rule("RULE")
        self.assertEqual(len({c.group for c in compiled.captures}), 4)
        self.assertEqual(compiled.source, compiler.compile_rule("RULE").source)

    def test_alternation_and_conversion_retry(self):
        compiler = GrokRuleCompiler({"DATA": ".*?", "REST": ".*"},
                                    {"RULE": "%{DATA:number:int}%{REST:rest}",
                                     "ALT": "%{DATA:value:int}|%{REST:value}"})
        reference = CompleteRule(r"(?<n>.*?)(?<r>.*)",
                                 (Capture("n", ("number",), "int"), Capture("r", ("rest",))))
        self.assert_differential(compiler, "RULE", reference, ("12abc", "abc", "", "123"))
        compiled = compiler.compile_rule("ALT")
        self.assertEqual(CompleteRule(compiled.source, compiled.captures).first_valid_record("a"),
                         {"value": "a"})

    def test_lexical_islands(self):
        compiler = GrokRuleCompiler({}, {
            "RULE": r"\Q%{UNKNOWN}(?<fake>x)\E[[:alpha:]](?#%{UNKNOWN})\%\{UNKNOWN\}",
            "CLASS": r"[%{X}]",

            "ATOM": "a",
        })
        compiled = compiler.compile_rule("RULE")
        self.assertEqual(compiled.captures, ())
        self.assertIsNotNone(compiled.pattern.fullmatch("%{UNKNOWN}(?<fake>x)b%{UNKNOWN}"))
        self.assertIsNotNone(compiler.compile_rule("CLASS").pattern.fullmatch("%"))
        # \cA is a control escape, not two independent tokens.
        control = GrokRuleCompiler({"ATOM": "a"}, {"RULE": r"\cA%{ATOM}"}).compile_rule("RULE")
        self.assertIsNotNone(control.pattern.fullmatch("\x01a"))

    def test_alt_bsux_escape_boundaries(self):
        # Direct binding witnesses establish the actual lexical semantics.
        for source, subject in ((r"\x{2}", "xx"), (r"\x61", "a"),
                                (r"\u0061", "a"), (r"\x{(?<foo>a)}", "x{a}")):
            with self.subTest(source=source):
                self.assertIsNotNone(pcre2.fullmatch(source, subject))
        reference = CompleteRule(r"\x{(?<foo>a)}", (Capture("foo", ("foo",)),))
        compiler = GrokRuleCompiler({}, {"RULE": r"\x{(?<foo>a)}"})
        self.assert_differential(compiler, "RULE", reference, ("x{a}", "xa", ""))
        compiled = compiler.compile_rule("RULE", jit=False)
        self.assertEqual(compiled.captures, (Capture("g0", ("foo",)),))
        self.assertEqual(first_record(compiled, "x{a}"), {"foo": "a"})
        # The same construct inside a quoted literal must stay inert.
        quoted = GrokRuleCompiler({"Q": r"\Q\x{(?<foo>a)}\E"}, {}).compile_rule("Q")
        self.assertEqual(quoted.captures, ())
        self.assertIsNotNone(quoted.pattern.fullmatch(r"\x{(?<foo>a)}"))
        with self.assertRaisesRegex(ValueError, "Undefined Grok reference"):
            GrokRuleCompiler({"R": r"\x{%{MISSING}}"}, {}).compile_rule("R")
        # Existing binding protection: code-unit matching is not supported.
        with self.assertRaises(ValueError):
            GrokRuleCompiler({"R": r"\C"}, {}).compile_rule("R")

    def test_scoped_options_and_lookarounds(self):
        compiler = GrokRuleCompiler({"INSENSITIVE": "(?i)a", "B": "b"},
                                    {"RULE": "%{INSENSITIVE}%{B}(?<=b)(?!c)"})
        self.assertIsNotNone(compiler.compile_rule("RULE").pattern.fullmatch("Ab"))
        self.assertIsNone(compiler.compile_rule("RULE").pattern.fullmatch("AB"))

    def test_invalid_or_unsupported_inputs(self):
        for body in ("%{MISSING}", "%{A:bad[]}", "%{A:x:bool}", "%{A:x:}",
                     "%{A", r"(a)\1", r"(?<x>a)\k<x>", r"(?R)", r"(?|a|b)",
                     r"(?(1)a|b)", r"(?x)a # comment", r"(*ACCEPT)", r"\K",
                     r"\Qunterminated", "[a", "(a", "a)", "[z-a]"):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, "Cannot compile Grok rule RULE"):
                GrokRuleCompiler({"A": "a"}, {"RULE": body}).compile_rule("RULE")
        with self.assertRaisesRegex(ValueError, "Cyclic Grok reference"):
            GrokRuleCompiler({}, {"A": "%{B}", "B": "%{A}"}).compile_rule("A")
        with self.assertRaises(ValueError):
            GrokRuleCompiler({"A": "a"}, {"A": "b"})

    def test_representative_corpus_rules_and_sample_records(self):
        loader = RuleLoader(str(ROOT / "patterns"), False)
        base, complex_rules = loader.load()
        self.assertFalse(loader.errors, loader.errors)
        compiler = GrokRuleCompiler(base, complex_rules)
        for name in ("ZEEK_CONN", "ZEEK_DNS", "ZEEK_HTTP", "ZEEK_FILES", "RAILS3"):
            with self.subTest(rule=name):
                compiled = compiler.compile_rule(name)
                self.assertTrue(compiled.captures)
        for name, filename in (("ZEEK_CONN", "conn.log"), ("ZEEK_DNS", "dns.log")):
            text = next(line for line in (ROOT / "samples" / filename).read_text(
                encoding="utf-8").splitlines() if line and not line.startswith("#"))
            compiled = compiler.compile_rule(name)
            candidates = list(terminal_regex_matcher(compiled.source, compiled.captures)(text, 0))
            self.assertTrue(candidates, name)
            record = materialize(candidates[0].assignments)
            self.assertIsNotNone(record, name)
            self.assertEqual(record["timestamp"], text.split("\t")[0])
            self.assertEqual(record["source"]["ip"], text.split("\t")[2])
            self.assertEqual(record["source"]["port"], int(text.split("\t")[3]))
            self.assertEqual(record["destination"]["ip"], text.split("\t")[4])
            self.assertEqual(record["destination"]["port"], int(text.split("\t")[5]))

    def test_httpd_proxy_code_field(self):
        loader = RuleLoader(str(ROOT / "patterns"), False)
        base, complex_rules = loader.load()
        self.assertFalse(loader.errors)
        compiler = GrokRuleCompiler(base, complex_rules)
        for name in ("HTTPD24_ERRORLOG", "HTTPD_ERRORLOG"):
            compiled = compiler.compile_rule(name)
            for suffix, proxy in [
                (" (70008)Partial results: AH01075: failed", True),
                (" AH01075: failed", False),
            ]:
                subject = "[Mon Aug 31 09:30:48.958285 2015] [proxy_fcgi:error] [pid 28787]" + suffix
                record = first_record(compiled, subject)
                self.assertIsNotNone(record, name)
                error = record["apache"]["error"]
                if proxy:
                    self.assertEqual(error["proxy"]["error"]["code"], "70008")
                    self.assertEqual(error["proxy"]["error"]["message"], "Partial results")
                else:
                    self.assertNotIn("proxy", error)
        with self.assertRaises(ValueError):
            GrokRuleCompiler({"A": "a"}, {"R": "%{A:[field]?}"}).compile_rule("R")
