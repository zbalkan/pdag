from dataclasses import dataclass, field
from typing import Callable
import regex

ParserFunc = Callable[[str, int], tuple[str, int]] | None


@dataclass
class PDAGEdge:
    target: str
    parser: ParserFunc
    field: str
    priority: float


@dataclass
class PDAGNode:
    name: str
    edges: list[PDAGEdge] = field(default_factory=list)
    terminal: bool = False

    def add_edge(self, edge: PDAGEdge):
        self.edges.append(edge)
        self.edges.sort(key=lambda e: -e.priority)


def regex_parser(pattern: regex.Pattern) -> ParserFunc:
    def _parser(text: str, pos: int):
        while pos < len(text) and text[pos].isspace():
            pos += 1
        m = pattern.match(text[pos:])
        if not m:
            return None
        return m.group(0), pos + m.end()
    return _parser


class PDAG:
    def __init__(self, type_registry: dict[str, regex.Pattern],
                 complex_patterns: dict[str, str],
                 priority_table: dict[str, float]):
        self.nodes: dict[str, PDAGNode] = {}
        self.type_registry = type_registry
        self.complex_patterns = complex_patterns
        self.priority_table = priority_table
        self.start = "__START__"
        self.nodes[self.start] = PDAGNode(self.start)

        for rule_name in complex_patterns:
            sequence = self._flatten(rule_name)
            self._add_rule(rule_name, sequence)

    def _flatten(self, rule_name: str, seen=None) -> list[dict[str, str]]:
        if seen is None:
            seen = set()
        if rule_name in seen:
            raise ValueError(f"Cyclic reference in rule: {rule_name}")
        seen.add(rule_name)

        body = self.complex_patterns.get(rule_name)
        if not body:
            raise ValueError(f"Missing complex pattern: {rule_name}")
        try:
            tokens = regex.findall(r"%\{([A-Za-z0-9_]+)(?::([^\}]+))?\}", body)
        except Exception:
            tokens = []

        sequence = []
        for t, field in tokens:
            if t in self.type_registry:
                sequence.append({"type": t, "field": field})
            elif t in self.complex_patterns:
                sequence.extend(self._flatten(t, seen.copy()))
            else:
                raise ValueError(f"Unknown token {t} in {rule_name}")
        return sequence

    def _add_rule(self, rule_name: str, sequence: list[dict[str, str]]):
        current = self.nodes[self.start]
        for token in sequence:
            tname = token["type"]
            fname = token["field"]

            parser = regex_parser(self.type_registry[tname])
            priority = self.priority_table.get(tname, 0.0)
            edge_target = f"{current.name}->{fname}"

            if edge_target not in self.nodes:
                self.nodes[edge_target] = PDAGNode(edge_target)

            edge = PDAGEdge(target=edge_target, parser=parser, field=fname, priority=priority)
            current.add_edge(edge)
            current = self.nodes[edge_target]
        current.terminal = True

    def _normalize_rec(self, node: PDAGNode, text: str, pos: int, result: dict[str, str]) -> dict[str, str] | None:
        if not node.edges:
            if node.terminal and pos == len(text):
                return result
            return None

        for edge in node.edges:
            if edge.parser is None:
                raise Exception(f"Edge '{edge}' does not have a parser.")

            parsed = edge.parser(text, pos)
            if not parsed:
                continue
            token, new_pos = parsed
            new_result = result.copy()
            if edge.field:
                new_result[edge.field] = token
            res = self._normalize_rec(self.nodes[edge.target], text, new_pos, new_result)
            if res:
                return res
        return None

    def normalize(self, text: str) -> dict[str, str] | None:
        res = self._normalize_rec(self.nodes[self.start], text, 0, {})

        return res
