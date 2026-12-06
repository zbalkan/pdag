"""C03 registry roles, source separation and atomic build validation."""
import itertools
from pathlib import Path
import tempfile
import unittest

import pcre2

from motif_registry import InvalidRulebaseError, build_registry, load_registry
from priority import Relation, compare, union_inclusions


class MotifRegistryTests(unittest.TestCase):
    def test_roles_and_explicit_entrypoints(self):
        base = {"ATOM": "[ab]", "LITERAL": "login"}
        complex_ = {"INNER": "%{ATOM:value}", "RULE": "%{INNER}:%{ATOM:other}"}
        generated = {"TAIL": "%{ATOM:tail}", "EMPTY": ""}
        registry = build_registry(base, complex_, ("RULE", "LITERAL"), generated=generated)
        self.assertEqual(registry.entrypoints, ("LITERAL", "RULE"))
        self.assertEqual({name: motif.role for name, motif in registry.entries.items()},
                         {"ATOM": "base", "LITERAL": "base", "INNER": "complex",
                          "RULE": "complex", "TAIL": "composite", "EMPTY": "composite"})
        self.assertEqual(registry.entries["INNER"].semantic_source, "(?:[ab])")
        self.assertEqual(registry.entries["INNER"].rank, registry.entries["ATOM"].rank)
        self.assertEqual(registry.entries["TAIL"].rank, registry.entries["ATOM"].rank)
        self.assertEqual(registry.entries["INNER"].compiled.captures[0].path, ("value",))
        self.assertEqual(registry.entries["TAIL"].compiled.captures[0].path, ("tail",))
        self.assertIsNotNone(registry.entries["EMPTY"].compiled.pattern.fullmatch(""))
        with self.assertRaises(TypeError):
            registry.entries["NEW"] = registry.entries["ATOM"]
        base["ATOM"] = "z"
        self.assertEqual(registry.entries["ATOM"].raw_source, "[ab]")

    def test_semantic_projection_preserves_lexical_islands(self):
        registry = build_registry({}, {
            "R": r"\Q(?<g0>x)\E[[:alpha:]](?#(?<g1>)\cA(?i:%{INNER})",
            "INNER": r"(?<[nested][value]>a)",
        }, ("R",))
        motif = registry.entries["R"]
        self.assertEqual(motif.semantic_source,
                         r"\Q(?<g0>x)\E[[:alpha:]](?#(?<g1>)\cA(?i:(?:(?:a)))")
        semantic = pcre2.compile(motif.semantic_source, jit=False)
        for text in ("(?<g0>x)b\x01A", "(?<g0>x)b\x01a", "(?<g0>x)b\x01B", ""):
            with self.subTest(text=text):
                self.assertEqual(semantic.fullmatch(text) is None,
                                 motif.compiled.pattern.fullmatch(text) is None)
        self.assertIsNotNone(semantic.fullmatch("(?<g0>x)b\x01A"))
        self.assertEqual(motif.compiled.captures[0].path, ("nested", "value"))

    def test_union_constraints_and_permutation_invariance(self):
        base = {"A": r"(?<!x)a", "B": "b", "U": "(?:%{A}|%{B})"}
        complex_ = {"CAP": "%{A:field}"}
        generated = {"TAIL": "%{B:field}"}
        expected = None
        for items in itertools.permutations(base.items()):
            registry = build_registry(dict(items), complex_, ("CAP", "U"),
                                      generated=generated, overrides={"U": 100})
            ranks = {name: motif.rank for name, motif in registry.entries.items()}
            if expected is None:
                expected = ranks
            self.assertEqual(ranks, expected)
            self.assertGreater(ranks["A"], ranks["U"])
            self.assertGreater(ranks["B"], ranks["U"])
            self.assertEqual(ranks["B"], ranks["TAIL"])
            sources = {name: motif.semantic_source for name, motif in registry.entries.items()}
            self.assertIs(compare(sources["A"], sources["U"]), Relation.UNKNOWN)
            self.assertEqual(union_inclusions(sources, base), {("A", "U"), ("B", "U")})
        reversed_selection = build_registry(base, complex_, ("U", "CAP"),
                                            generated=generated, overrides={"U": 100})
        self.assertEqual(reversed_selection.entrypoints, ("CAP", "U"))

    def test_invalid_builds(self):
        for base, complex_, selected, generated in (
            ({"A": "a"}, {"A": "b"}, ("A",), {}),
            ({"A": "a"}, {}, ("A",), {"A": "b"}),
            ({"A": "a"}, {}, ("A", "A"), {}),
            ({"A": "a"}, {}, ("MISSING",), {}),
            ({"A": "a"}, {}, ("TAIL",), {"TAIL": "a"}),
            ({"A": "(?<x>a)"}, {}, ("A",), {}),
            ({}, {"A": "a"}, ("A",), {}),
            ({"A": "a", "UNUSED": "["}, {}, ("A",), {}),
            ({"A": "%{MISSING}"}, {}, ("A",), {}),
            ({"A": "a"}, {}, ("A",), {"TAIL": "%{MISSING}"}),
        ):
            with self.subTest(base=base, complex_=complex_, selected=selected, generated=generated):
                with self.assertRaises(InvalidRulebaseError):
                    build_registry(base, complex_, selected, generated=generated)
        with self.assertRaises(InvalidRulebaseError):
            build_registry({"A": "a"}, {}, ("A",), overrides={"MISSING": 1})
        self.assertEqual(build_registry({"A": "a"}, {}, ()).entrypoints, ())

    def test_generated_namespace_does_not_repair_originals(self):
        for base, complex_, selected in (
            ({"A": "%{TAIL}"}, {}, ("A",)),
            ({"A": "a", "UNUSED": "%{TAIL}"}, {}, ("A",)),
            ({"A": "a"}, {"R": "%{TAIL:field}"}, ("R",)),
            ({"A": "%{B}", "B": "%{TAIL}"}, {}, ("A",)),
        ):
            with self.subTest(base=base, complex_=complex_, selected=selected):
                with self.assertRaisesRegex(InvalidRulebaseError, "Undefined Grok reference: TAIL"):
                    build_registry(base, complex_, selected, generated={"TAIL": "a"})
        registry = build_registry({"A": "a"}, {}, ("A",),
                                  generated={"TAIL": "%{A:field}"})
        self.assertEqual(registry.entries["TAIL"].compiled.captures[0].path, ("field",))
        self.assertEqual(registry.entrypoints, ("A",))

    def test_load_registry_error_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory, "patterns")
            file.write_text("A %{MISSING}\n", encoding="utf-8")
            with self.assertRaisesRegex(InvalidRulebaseError, "undefined reference MISSING"):
                load_registry(directory, ("A",))
            file.write_text("A (\n", encoding="utf-8")
            with self.assertRaisesRegex(InvalidRulebaseError, "Cannot compile Grok rule A"):
                load_registry(directory, ("A",))
            file.write_text("A a\n", encoding="utf-8")
            self.assertEqual(load_registry(directory, ("A",)).entrypoints, ("A",))
