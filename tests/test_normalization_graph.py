from dataclasses import FrozenInstanceError
import unittest

from normalization_graph import Candidate, Edge, GraphBuilder, literal_matcher


def captured(value, path=("value",), consumed=1):
    def match(text, offset):
        if offset + consumed <= len(text):
            yield Candidate(offset + consumed, ((path, value),))
    return match


class GraphTests(unittest.TestCase):
    def test_priority_parallel_and_shuffled_edges(self):
        for reverse in [False, True]:
            builder = GraphBuilder()
            end = builder.add_node(accepting=True)
            edges = [Edge(end, 2, ("B",), captured("higher")),
                     Edge(end, 1, ("A",), captured("lower"))]
            for edge in reversed(edges) if reverse else edges:
                builder.add_edge(0, edge)
            graph = builder.freeze()
            self.assertEqual(graph.normalize("x"), {"value": "higher"})
            self.assertEqual(len(graph.nodes[0].edges), 2)

    def test_downstream_failure_and_no_extraction_leak(self):
        builder = GraphBuilder()
        bad = builder.add_node()
        good = builder.add_node()
        end = builder.add_node(accepting=True)
        builder.add_edge(0, Edge(bad, 2, ("bad",), captured("x", ("source", "bad"))))
        builder.add_edge(0, Edge(good, 1, ("good",), captured("y", ("source", "good"))))
        builder.add_edge(bad, Edge(end, 1, ("fail",), literal_matcher("!")))
        builder.add_edge(good, Edge(end, 1, ("pass",), literal_matcher("?")))
        graph = builder.freeze()
        self.assertEqual(graph.normalize("x?"), {"source": {"good": "y"}})

    def test_shared_node_and_alternative_endpoints(self):
        def endpoints(text, offset):
            yield Candidate(offset)
            yield Candidate(offset + 1, ((("value",), text[offset]),))
        builder = GraphBuilder()
        shared = builder.add_node()
        end = builder.add_node(accepting=True)
        builder.add_edge(0, Edge(shared, 1, ("variable",), endpoints))
        builder.add_edge(shared, Edge(end, 1, ("delimiter",), literal_matcher(":")))
        self.assertEqual(builder.freeze().normalize("x:"), {"value": "x"})

    def test_terminal_with_children_and_empty_record(self):
        builder = GraphBuilder()
        builder.mark_accepting(0)
        end = builder.add_node(accepting=True)
        builder.add_edge(0, Edge(end, 1, ("x",), literal_matcher("x")))
        graph = builder.freeze()
        self.assertEqual(graph.normalize(""), {})
        self.assertEqual(graph.normalize("x"), {})
        self.assertIsNone(graph.normalize("xx"))

    def test_conflicting_values_backtrack(self):
        builder = GraphBuilder()
        first = builder.add_node()
        end = builder.add_node(accepting=True)
        builder.add_edge(0, Edge(first, 1, ("first",), captured(1)))
        builder.add_edge(first, Edge(end, 2, ("conflict",), captured(True)))
        builder.add_edge(first, Edge(end, 1, ("same",), captured(1)))
        self.assertEqual(builder.freeze().normalize("xx"), {"value": 1})

    def test_nested_shape_conflict(self):
        builder = GraphBuilder()
        first = builder.add_node()
        end = builder.add_node(accepting=True)
        builder.add_edge(0, Edge(first, 1, ("first",), captured(1, ("a",))))
        builder.add_edge(first, Edge(end, 2, ("conflict",), captured(2, ("a", "b"))))
        builder.add_edge(first, Edge(end, 1, ("alternative",), captured(3, ("b",))))
        self.assertEqual(builder.freeze().normalize("xx"), {"a": 1, "b": 3})

    def test_cycle_and_ambiguous_keys(self):
        builder = GraphBuilder()
        builder.add_edge(0, Edge(0, 1, ("cycle",), literal_matcher("")))
        with self.assertRaises(ValueError):
            builder.freeze()
        builder = GraphBuilder()
        end = builder.add_node()
        for _ in range(2):
            builder.add_edge(0, Edge(end, 1, ("duplicate",), literal_matcher("x")))
        with self.assertRaises(ValueError):
            builder.freeze()

    def test_immutable_snapshot(self):
        builder = GraphBuilder()
        graph = builder.freeze()
        builder.mark_accepting(0)
        self.assertIsNone(graph.normalize(""))
        self.assertEqual(builder.freeze().normalize(""), {})
        with self.assertRaises(FrozenInstanceError):
            graph.nodes[0].accepting = True

    def test_zero_width_and_laziness(self):
        def forbidden(text, offset):
            raise AssertionError("A lower-priority alternative was evaluated")
        builder = GraphBuilder()
        end = builder.add_node(accepting=True)
        builder.add_edge(0, Edge(end, 2, ("empty",), literal_matcher("")))
        builder.add_edge(0, Edge(end, 1, ("forbidden",), forbidden))
        self.assertEqual(builder.freeze().normalize(""), {})
