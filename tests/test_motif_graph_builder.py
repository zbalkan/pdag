"""C05 initial motif decomposition and shared construction qualification."""
import unittest
from dataclasses import replace

from grok_rule_compiler import GrokRuleCompiler
from motif_graph_builder import Part, build_motif_graph, decompose
from test_canonical_grammar import DATA, independent_rule, record_key
from reference_normalizer import CompleteRule
from reference_precedence import make_rule_trace, reference_ranks, trace_winner
from priority import Relation, compare
from search_budget import DEFAULT_MAX_DEPTH, NormalizationResourceError, SearchBudget


def classify(definitions):
    compiler = GrokRuleCompiler(definitions, {})
    base, complex_ = {}, {}
    for name, source in definitions.items():
        target = complex_ if compiler.compile_rule(name, jit=False).captures else base
        target[name] = source
    return base, complex_


class MotifGraphBuilderTests(unittest.TestCase):
    def test_lexical_decomposition(self):
        raw = r"code\[%{INT:n:int}\]\t%{WORD}"
        base = {"INT": "[0-9]+", "WORD": r"\w+"}
        compiled = GrokRuleCompiler(base, {"R": raw}).compile_rule("R", jit=False)
        self.assertEqual(decompose(raw, compiled.source), (
            *(Part("literal", c) for c in "code["),
            Part("motif", "%{INT:n:int}", "INT"), Part("literal", "]"),
            Part("literal", "\t"), Part("motif", "%{WORD}", "WORD")))
        for raw in (r"%{INT:n:int}+z", r"a(?#comment)*b", r"a(?i)b",
                    r"x%{INT:n:int}|y", r"x\G", r"x%{START}"):
            with self.subTest(raw=raw):
                compiler = GrokRuleCompiler(base | {"START": r"\Ga"}, {"R": raw})
                compiled = compiler.compile_rule("R", jit=False)
                self.assertEqual(decompose(raw, compiled.source), (Part("composite", raw),))
        raw = r"x%{INT:n:int}(?:y|z)?"
        compiled = GrokRuleCompiler(base, {"R": raw}).compile_rule("R", jit=False)
        self.assertEqual(decompose(raw, compiled.source),
                         (Part("literal", "x"), Part("motif", "%{INT:n:int}", "INT"),
                          Part("composite", "(?:y|z)?")))

    def test_bounded_group_decomposition(self):
        base = {"A": "a", "B": "b"}
        raw = r"p(?:%{A:x}|-)?\t(?i:%{B:y})%{A:z}"
        graph, registry = build_motif_graph(base, {"R": raw}, ("R",))
        rule = registry.entries["R"].compiled
        self.assertEqual(decompose(raw, rule.source), (
            Part("literal", "p"),
            Part("composite", "(?:%{A:x}|-)?", terminal=False),
            Part("literal", "\t"),
            Part("composite", "(?i:%{B:y})", terminal=False),
            Part("motif", "%{A:z}", "A"),
        ))
        oracle = CompleteRule(rule.source, rule.captures, jit=False)
        for subject in ("pa\tBa", "p-\tba", "p\tBa", "p-\tbb", "pa\tBA"):
            self.assertEqual(graph.normalize(subject), oracle.first_valid_record(subject))

    def test_group_boundaries_and_atomicity(self):
        cases = (
            (r"(?:a|ab)c", ("ac", "abc", "ab")),
            (r"(?>a|ab)c", ("ac", "abc", "ab")),
            (r"(?:a|b)++b", ("ab", "abb", "b")),
            (r"(?<x>a|ab)c", ("ac", "abc", "ab")),
            (r"(?:a(?i)b)c", ("aBc", "aBC", "abc")),
            (r"(?:a)(?i)b", ("aB", "AB", "ab")),
            (r"(?:a)(?#comment)*b", ("b", "ab", "aaab")),
            (r"(?:\Q(a)\E|[()])%{A:x}", ("(a)a", "(a", ")a")),
            (r"a(?<=a)%{A:x}", ("aa", "ab")),
        )
        for raw, subjects in cases:
            with self.subTest(raw=raw):
                base, rules = classify({"A": "a", "R": raw})
                graph, registry = build_motif_graph(base, rules, ("R",))
                rule = registry.entries["R"].compiled
                oracle = CompleteRule(rule.source, rule.captures, jit=False)
                for subject in subjects:
                    self.assertEqual(graph.normalize(subject), oracle.first_valid_record(subject))

    def test_ignored_quote_quantifier_boundaries(self):
        # PCRE2 ignores isolated \E and empty \Q\E. A quantifier after
        # either still binds to the preceding atom, not the empty syntax.
        for marker in (r"\E", r"\Q\E"):
            for atom, captured in (("a", False), ("(?:a)", False),
                                   ("%{A:x}", True)):
                raw = atom + marker + "*b"
                with self.subTest(raw=raw):
                    base, rules = classify({"A": "a", "R": raw})
                    graph, registry = build_motif_graph(base, rules, ("R",))
                    rule = registry.entries["R"].compiled
                    self.assertEqual(decompose(raw, rule.source),
                                     (Part("composite", raw),))
                    oracle = CompleteRule(rule.source, rule.captures, jit=False)
                    for subject, expected in (
                        ("b", {}), ("aaab", {"x": "a"} if captured else {}),
                        ("aaa", None), ("abx", None),
                    ):
                        self.assertEqual(oracle.first_valid_record(subject), expected)
                        self.assertEqual(graph.normalize(subject), expected)

    def test_extended_quantifier_fallback_and_group_context(self):
        cases = (
            (r"(?:a){,2}b", ("b", "ab", "aab"), ("aaab", "a")),
            (r"(?:a){ 1, 2 }b", ("ab", "aab"), ("b", "aaab")),
            (r"(?:a){1,2}?b", ("ab", "aab"), ("b", "aaab")),
            (r"(?:a){1,2}+a", ("aaa",), ("a", "aa", "aaaa")),
            (r"(?i:a)(?-i:b)c", ("Abc", "abc"), ("aBc", "abC")),
            (r"(?:a(?i)b|c)d", ("aBd", "Cd"), ("aBD", "CD")),
            (r"a(?<!b)(?=b)b", ("ab",), ("aa", "bb")),
            (r"a(?!c)(?<=a)b", ("ab",), ("ac", "bb")),
            (r"(?:[[:alpha:]()]|\Q|()\E)b", ("ab", "(b", "|()b"), ("1b",)),
        )
        for raw, accepted, rejected in cases:
            with self.subTest(raw=raw):
                graph, registry = build_motif_graph({"R": raw}, {}, ("R",))
                rule = registry.entries["R"].compiled
                oracle = CompleteRule(rule.source, rule.captures, jit=False)
                for subject, expected in (
                    *((s, {}) for s in accepted), *((s, None) for s in rejected),
                ):
                    self.assertEqual(oracle.first_valid_record(subject), expected)
                    self.assertEqual(graph.normalize(subject), expected)

    def test_composite_terminal_identity_and_depth(self):
        base = {"A": "a"}
        rules = {"SHORT": "(?<x>a)", "LONG": "(?<x>a)b"}
        graph, _ = build_motif_graph(base, rules, rules)
        self.assertEqual(len(graph.nodes[0].edges), 2)
        self.assertEqual(graph.normalize_with_rule("a"), ("SHORT", {"x": "a"}))
        self.assertEqual(graph.normalize_with_rule("ab"), ("LONG", {"x": "a"}))
        raw = "".join(f"(?:%{{A:f{i}}})" for i in range(33))
        graph, registry = build_motif_graph(base, {"R": raw}, ("R",))
        rule = registry.entries["R"].compiled
        parts = decompose(raw, rule.source)
        self.assertEqual(len(parts), DEFAULT_MAX_DEPTH)
        self.assertTrue(parts[-1].terminal)
        self.assertTrue(all(not p.terminal for p in parts[:-1]))
        self.assertEqual(graph.normalize("a"*33),
                         CompleteRule(rule.source, rule.captures, jit=False).first_valid_record("a"*33))

    def test_shared_executable_edges_and_capture_identity(self):
        base = {"WORD": "[a-z]+"}
        rules = {"A": "id %{WORD:x} a", "B": "id %{WORD:x} b",
                 "C": "id %{WORD:y} c"}
        graph, registry = build_motif_graph(base, rules, rules)
        node = graph.nodes[0]
        for c in "id ":
            self.assertEqual(len(node.edges), 1)
            self.assertEqual(node.edges[0].order_key, ("literal", c))
            node = graph.nodes[node.edges[0].target]
        self.assertEqual(len(node.edges), 2)
        self.assertEqual({e.priority for e in node.edges}, {registry.entries["WORD"].rank})
        self.assertEqual({e.order_key for e in node.edges},
                         {("motif", "%{WORD:x}"), ("motif", "%{WORD:y}")})
        for name, field in (("A", "x"), ("B", "x"), ("C", "y")):
            self.assertEqual(graph.normalize_with_rule("id alice "+name.lower()),
                             (name, {field: "alice"}))

    def test_context_and_generated_composites(self):
        definitions = {"START": r"\Ga", "A": "x%{START:v}", "B": "x(?<=x)a",
                       "C": r"q%{LETTER:v}+", "LETTER": "a",
                       "D": "z(?i)abc", "E": r"p(?:a|b)"}
        base, complex_ = classify(definitions)
        graph, registry = build_motif_graph(base, complex_, ("A", "B", "C", "D", "E"))
        self.assertEqual(graph.normalize_with_rule("xa"), ("B", {}))
        self.assertEqual(graph.normalize_with_rule("qaaa"), ("C", {"v": "a"}))
        self.assertEqual(graph.normalize_with_rule("zABC"), ("D", {}))
        self.assertIsNone(graph.normalize("ZABC"))
        self.assertEqual(graph.normalize_with_rule("pb"), ("E", {}))
        self.assertTrue(any(e.role == "composite" for e in registry.entries.values()))
        self.assertNotIn("START", registry.entrypoints)

    def test_alt_bsux_graph_and_semantic_projection(self):
        definitions = {"A": "a", "R": r"prefix\x{%{A:field}}"}
        base, complex_ = classify(definitions)
        graph, registry = build_motif_graph(base, complex_, ("R",))
        self.assertEqual(graph.normalize_with_rule("prefixx{a}"), ("R", {"field": "a"}))
        self.assertIsNone(graph.normalize("prefixxa"))
        self.assertEqual(registry.entries["R"].semantic_source, r"prefix\x{(?:a)}")
        self.assertEqual(registry.entries["R"].compiled.captures[0].path, ("field",))

    def test_native_depth_boundary(self):
        for count in (31, 32, 33, 40):
            with self.subTest(count=count):
                raw = r"\[" + r"\t".join(f"%{{ATOM:f{i}}}" for i in range(count)) + r"\]"
                base = {"ATOM": "a"}
                graph, registry = build_motif_graph(base, {"R": raw}, ("R",))
                rule = registry.entries["R"].compiled
                path = decompose(raw, rule.source)
                self.assertEqual(sum(p.kind != "literal" for p in path),
                                 min(count, DEFAULT_MAX_DEPTH))
                self.assertEqual(path[-1].kind, "composite" if count > DEFAULT_MAX_DEPTH else "literal")
                oracle = CompleteRule(rule.source, rule.captures, jit=False)
                subject = "[" + "\t".join("a" for _ in range(count)) + "]"
                budget = SearchBudget()
                expected = {"f%d" % i: "a" for i in range(count)}
                self.assertEqual(oracle.first_valid_record(subject), expected)
                self.assertEqual(graph.normalize_with_rule(subject, budget=budget), ("R", expected))
                self.assertEqual(budget.depth, 0)
                self.assertIsNone(graph.normalize(subject[:-1]))
                small = SearchBudget(max_depth=30)
                with self.assertRaisesRegex(NormalizationResourceError, "Continuation depth"):
                    graph.normalize_with_rule(subject, budget=small)
                self.assertEqual(small.depth, 0)
                self.assertEqual(graph.normalize(subject), expected)

    def test_depth_with_existing_suffix_and_nullable_motifs(self):
        prefix = "%{EMPTY}" * 31
        base = {"EMPTY": "", "LAZY": "a*?"}
        rules = {"SHORT": prefix + "%{LAZY:v}b",
                 "LONG": prefix + "%{LAZY:v}ab",
                 "TAIL": prefix + "%{LAZY:v}(?:c|d)"}
        graph, registry = build_motif_graph(base, rules, rules)
        reverse, _ = build_motif_graph(base, rules, reversed(rules))
        for name in rules:
            rule = registry.entries[name].compiled
            path = decompose(rules[name], rule.source)
            self.assertLessEqual(sum(p.kind != "literal" for p in path), DEFAULT_MAX_DEPTH)
            single, _ = build_motif_graph(base, rules, (name,))
            oracle = CompleteRule(rule.source, rule.captures, jit=False)
            for subject in ("ab", "aab", "b", "ac", "d", ""):
                self.assertEqual(single.normalize(subject), oracle.first_valid_record(subject))
        # SHORT and LONG keep the shared lazy motif; candidate-first traversal
        # must still try LONG at the empty candidate before SHORT at 'a'.
        self.assertEqual(graph.normalize_with_rule("ab"), ("LONG", {"v": ""}))
        self.assertEqual(graph.normalize_with_rule("aab"), ("LONG", {"v": "a"}))
        self.assertEqual(graph.normalize_with_rule("b"), ("SHORT", {"v": ""}))
        for subject in ("ab", "aab", "b", "ac", "d", ""):
            self.assertEqual(graph.normalize_with_rule(subject),
                             reverse.normalize_with_rule(subject))

    def test_generated_composite_precedence_and_literal_first(self):
        definitions = {
            "NARROW": "[ab]", "BROAD": "[abc]",
            "R_LITERAL": "pax",
            "R_NARROW": "p(?:%{NARROW:x})x",
            "R_BROAD": "p(?:%{BROAD:y})x",
        }
        base, complex_ = classify(definitions)
        names = ("R_LITERAL", "R_NARROW", "R_BROAD")
        graph, registry = build_motif_graph(base, complex_, names)
        reverse, _ = build_motif_graph(base, complex_, reversed(names))
        generated = {m.raw_source: m for m in registry.entries.values()
                     if m.role == "composite"}
        narrow = generated["(?:%{NARROW:x})"]
        broad = generated["(?:%{BROAD:y})"]
        self.assertIs(compare(narrow.semantic_source, broad.semantic_source),
                      Relation.STRICT_SUBSET)
        self.assertGreater(narrow.rank, broad.rank)
        self.assertEqual(narrow.rank, registry.entries["NARROW"].rank)
        self.assertEqual(broad.rank, registry.entries["BROAD"].rank)
        # Literal-first at the common prefix; otherwise strict inclusion.
        # These expectations follow [ab] < [abc], not observed graph winners.
        for subject, expected in (
            ("pax", ("R_LITERAL", {})),
            ("pbx", ("R_NARROW", {"x": "b"})),
            ("pcx", ("R_BROAD", {"y": "c"})),
            ("pdx", None),
        ):
            self.assertEqual(record_key(graph.normalize_with_rule(subject)),
                             record_key(expected))
            self.assertEqual(record_key(reverse.normalize_with_rule(subject)),
                             record_key(expected))

    def test_canonical_single_rule_and_combined_graphs(self):
        for group in DATA["groups"]:
            definitions = DATA["common_definitions"] | group["definitions"] | group["rules"]
            base, complex_ = classify(definitions)
            names = tuple(group["rules"])
            preferences = group.get("priority_preferences")
            graph, registry = build_motif_graph(base, complex_, names, overrides=preferences)
            ranks, _ = reference_ranks(registry, preferences)
            self.assertEqual({name: motif.rank for name, motif in registry.entries.items()}, ranks)
            reverse, _ = build_motif_graph(dict(reversed(tuple(base.items()))),
                                           dict(reversed(tuple(complex_.items()))),
                                           reversed(names), overrides=preferences)
            if group["id"] == "T04_SPECIFICITY":
                ip, word = (registry.entries[name] for name in ("IPV4", "WORD"))
                self.assertIs(compare(ip.semantic_source, word.semantic_source),
                              Relation.STRICT_SUBSET)
                self.assertGreater(ip.rank, word.rank)
            if group["id"] == "T05_OVERLAP":
                flt, hx = (registry.entries[name] for name in ("FLOAT", "HEX"))
                self.assertIs(compare(flt.semantic_source, hx.semantic_source),
                              Relation.OVERLAPPING)
                self.assertGreater(flt.rank, hx.rank)
            single = {name: build_motif_graph(base, complex_, (name,), overrides=preferences)[0]
                      for name in names}
            oracle = {name: independent_rule(definitions, name) for name in names}
            trace = {name: make_rule_trace(base, complex_, registry, name) for name in names}
            uncached = replace(graph, failure_reusable=frozenset())
            uncached_single = {name: replace(g, failure_reusable=frozenset())
                               for name, g in single.items()}
            def topology(g):
                return [(n.accepting, [(e.target, e.priority, e.order_key) for e in n.edges])
                        for n in g.nodes]
            self.assertEqual(topology(graph), topology(reverse))
            for case in group["cases"]:
                with self.subTest(case=case["id"]):
                    subject = case["subject"]
                    expected = {name: record for name, ref in oracle.items()
                                if (record := ref.first_valid_record(subject)) is not None}
                    for name, g in single.items():
                        target = (name, expected[name]) if name in expected else None
                        self.assertEqual(record_key(g.normalize_with_rule(subject)), record_key(target))
                        self.assertEqual(record_key(uncached_single[name].normalize_with_rule(subject)),
                                         record_key(target))
                    actual = graph.normalize_with_rule(subject)
                    self.assertEqual(record_key(actual),
                                     record_key(uncached.normalize_with_rule(subject)))
                    self.assertEqual(record_key(actual), record_key(reverse.normalize_with_rule(subject)))
                    winner = case["expected_rule"]
                    if len(expected) > 1:
                        traces = {name: trace[name](subject) for name in expected}
                        for name, result in traces.items():
                            self.assertIsNotNone(result, name)
                            self.assertEqual(record_key(result[1]), record_key(expected[name]))
                        self.assertEqual(trace_winner(traces), winner)
                    target = None if winner is None else (winner, case["expected_record"])
                    self.assertEqual(record_key(actual), record_key(target))
