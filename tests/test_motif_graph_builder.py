"""C05 initial motif decomposition and shared construction qualification."""
import unittest

from grok_rule_compiler import GrokRuleCompiler
from motif_graph_builder import Part, build_motif_graph, decompose
from test_canonical_grammar import DATA, independent_rule, record_key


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

    def test_canonical_single_rule_and_combined_graphs(self):
        for group in DATA["groups"]:
            definitions = DATA["common_definitions"] | group["definitions"] | group["rules"]
            base, complex_ = classify(definitions)
            names = tuple(group["rules"])
            graph, _ = build_motif_graph(base, complex_, names)
            reverse, _ = build_motif_graph(dict(reversed(tuple(base.items()))),
                                           dict(reversed(tuple(complex_.items()))),
                                           reversed(names))
            single = {name: build_motif_graph(base, complex_, (name,))[0] for name in names}
            oracle = {name: independent_rule(definitions, name) for name in names}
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
                    actual = graph.normalize_with_rule(subject)
                    self.assertEqual(record_key(actual), record_key(reverse.normalize_with_rule(subject)))
                    if group["id"] in ("T04_SPECIFICITY", "T05_OVERLAP") and len(expected) > 1:
                        # C06 owns final registry precedence qualification.
                        self.assertIsNotNone(actual)
                        self.assertIn(actual[0], expected)
                        self.assertEqual(record_key(actual[1]), record_key(expected[actual[0]]))
                    else:
                        winner = case["expected_rule"]
                        target = None if winner is None else (winner, case["expected_record"])
                        self.assertEqual(record_key(actual), record_key(target))
