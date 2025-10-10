"""
pdag.py — Probabilistic Directed Acyclic Graph (PDAG) implementation
Faithful to liblognorm semantics, adapted for Grok-compatible rule parsing.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, TYPE_CHECKING
import regex
import logging

from grok_rule_tokens import LiteralToken, RuleEntry

if TYPE_CHECKING:
    from grok_type import GrokType  # for static typing only

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Edge and Node Model
# ---------------------------------------------------------------------------

class EdgeKind(Enum):
    """PDAG edge types (maps to liblognorm parsers)."""
    LITERAL = 1   # ln_fixedStr parser
    MOTIF = 2     # ln_field or type parser
    EPSILON = 3   # ε-transitions for optional groups (no text consumed)


@dataclass
class PDAGEdge:
    """Represents a transition in the PDAG."""
    kind: EdgeKind
    label: str
    parser: Callable[[str, int], tuple[str, int] | None]
    field_name: str | None
    target: "PDAGNode"
    priority: int

    def __hash__(self):
        return hash((self.kind, self.label, id(self.target)))

    def __repr__(self):
        return f"{self.kind.name}:{self.label}->{self.target.id}"


@dataclass
class PDAGNode:
    """Represents a node in the PDAG."""
    id: int
    edges: list[PDAGEdge] = field(default_factory=list)
    terminal: bool = False

    def signature(self) -> tuple:
        """Structural signature for deduplication."""
        return tuple(sorted(
            (e.kind.name, e.label, e.field_name or "", id(e.target))
            for e in self.edges
        ))

    def __repr__(self):
        edge_str = ", ".join(f"{e.kind.name}:{e.label}->{e.target.id}" for e in self.edges)
        return f"PDAGNode(id={self.id}, term={self.terminal}, edges=[{edge_str}])"


# ---------------------------------------------------------------------------
# PDAG Core
# ---------------------------------------------------------------------------

class PDAG:
    """Faithful implementation of liblognorm’s PDAG core, Grok-adapted."""

    def __init__(self, type_registry: dict[str, "GrokType"]):
        self.type_registry = type_registry
        self.root = PDAGNode(id=0)
        self.nodes: list[PDAGNode] = [self.root]
        self._next_id = 1
        logger.debug("PDAG initialized with empty root node.")

    
    def add_rule_entry(self, rule_entry: RuleEntry):
        """Insert a rule’s token chain into the PDAG."""
        logger.debug("Adding rule '%s' to PDAG...", rule_entry.name)
        current = self.root

        for token in self._iter_expr_tokens(rule_entry.expr_tree):
            logger.debug("  Processing token: %s", token)
            next_node = PDAGNode(id=self._next_id)
            self._next_id += 1

            if isinstance(token, LiteralToken):
                parser = self._make_literal_parser(token.text)
                edge = PDAGEdge(
                    kind=EdgeKind.LITERAL,
                    label=token.text,
                    parser=parser,
                    field_name=None,
                    target=next_node,
                    priority=len(token.text) * 1000,
                )
                logger.debug("    Added literal edge: %s", edge)
            else:  # MOTIF
                gtype = self.type_registry.get(token.type_name)
                if not gtype:
                    raise ValueError(f"Unknown Grok type '{token.type_name}' in rule '{rule_entry.name}'")
                edge = PDAGEdge(
                    kind=EdgeKind.MOTIF,
                    label=token.type_name,
                    parser=gtype.parser_func,
                    field_name=token.field_name,
                    target=next_node,
                    priority=gtype.priority,
                )
                logger.debug("    Added motif edge: %s", edge)

            current.edges.append(edge)
            self.nodes.append(next_node)
            logger.debug("    Linked node %d -> node %d", current.id, next_node.id)
            current = next_node

        current.terminal = True
        logger.debug("Rule '%s' chain complete. Terminal node: %d", rule_entry.name, current.id)

    # -----------------------------------------------------------------------
    # 2. Collapse
    # -----------------------------------------------------------------------
    def collapse(self):
        """Merge structurally identical subgraphs (pdagCollapse)."""
        logger.info("Starting PDAG collapse (initial nodes=%d)...", len(self.nodes))
        changed = True
        iteration = 0
        while changed:
            iteration += 1
            changed = False
            signature_map: dict[tuple, PDAGNode] = {}
            for node in list(self.nodes):
                sig = node.signature()
                if sig in signature_map:
                    canonical = signature_map[sig]
                    logger.debug("  Merging duplicate node %d -> canonical %d", node.id, canonical.id)
                    self._redirect_edges(node, canonical)
                    self.nodes.remove(node)
                    changed = True
                else:
                    signature_map[sig] = node
            logger.info("Collapse iteration %d complete (remaining nodes=%d)", iteration, len(self.nodes))
        logger.info("PDAG collapse complete. Total nodes: %d", len(self.nodes))

    def _redirect_edges(self, old: PDAGNode, new: PDAGNode):
        """Redirect all edges pointing to `old` toward `new`."""
        for n in self.nodes:
            for e in n.edges:
                if e.target is old:
                    logger.debug("  Redirecting edge %s target %d -> %d", e, old.id, new.id)
                    e.target = new

    # -----------------------------------------------------------------------
    # 3. Normalization / matching
    # -----------------------------------------------------------------------
    def normalize(self, text: str) -> dict[str, object] | None:
        """Run deterministic PDAG traversal (pdagMatch)."""
        logger.debug("Starting normalization for input: '%s'", text)
        stack: list[tuple[PDAGNode, int, dict[str, object]]] = [(self.root, 0, {})]
        visited = 0

        while stack:
            node, pos, result = stack.pop()
            visited += 1
            logger.debug("  Visiting node %d, pos=%d, partial=%s", node.id, pos, result)

            if pos == len(text) and node.terminal:
                logger.debug("  Match successful at node %d after %d steps", node.id, visited)
                return result

            for edge in sorted(node.edges, key=lambda e: -e.priority):
                parsed = edge.parser(text, pos)
                if not parsed:
                    logger.debug("    Edge %s failed at pos %d", edge, pos)
                    continue
                match, new_pos = parsed
                new_result = result.copy()
                if edge.field_name:
                    self._deep_set(new_result, edge.field_name, match.strip())
                    logger.debug("    Captured field %s='%s'", edge.field_name, match.strip())
                stack.append((edge.target, new_pos, new_result))
                logger.debug("    Following edge %s -> node %d (new_pos=%d)", edge, edge.target.id, new_pos)

        logger.debug("No match found after %d expansions", visited)
        return None

    def _deep_set(self, result: dict[str, object], field_path: str, value: object):
        """Set nested field path (e.g., 'ctx.user.name')."""
        parts = field_path.split('.')
        cur: dict[str, object] = result  # force Pylance to see dict
        for p in parts[:-1]:
            if p not in cur or not isinstance(cur[p], dict):
                cur[p] = {}
            cur = cur[p]  # type: ignore[assignment]
        cur[parts[-1]] = value
        logger.debug("      Set nested field %s = %s", field_path, value)

    # -----------------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------------
    def _make_literal_parser(self, text: str):
        """Generate a regex-based parser for fixed literals."""
        pat = regex.compile(regex.escape(text))
        logger.debug("  Compiled literal regex for '%s'", text)

        def _parser(msg: str, pos: int):
            m = pat.match(msg, pos)
            if not m:
                return None
            return (m.group(0), m.end())

        return _parser

    def __repr__(self):
        return f"PDAG(nodes={len(self.nodes)})"

    # -----------------------------------------------------------------------
    # 4. Visualization (Graphviz DOT exporter)
    # -----------------------------------------------------------------------
    def trace_dump(self, filename: str | None = None, highlight: bool = True) -> str:
        """
        Export the PDAG as Graphviz DOT format for visualization.
        This mirrors liblognorm's dbgprintGraph(), but produces structured output.

        Args:
            filename: if provided, writes DOT output to file.
            highlight: if True, colors LITERAL (blue) and MOTIF (green) edges.

        Returns:
            str: DOT source representation.
        """
        lines: list[str] = []
        lines.append("digraph PDAG {")
        lines.append("  rankdir=LR;")  # left-to-right visualization
        lines.append('  node [shape=circle, fontname="Courier", fontsize=10];')
        lines.append('  edge [fontname="Courier", fontsize=9];')

        for node in self.nodes:
            shape = "doublecircle" if node.terminal else "circle"
            label = f"n{node.id}"
            lines.append(f'  n{node.id} [label="{label}", shape={shape}];')

            for edge in node.edges:
                color = "black"
                if highlight:
                    if edge.kind == EdgeKind.LITERAL:
                        color = "blue"
                    elif edge.kind == EdgeKind.MOTIF:
                        color = "green"
                field = f" ({edge.field_name})" if edge.field_name else ""
                safe_label = edge.label.replace("\\", "\\\\").replace('"', '\\"')
                lines.append(
                    f'  n{node.id} -> n{edge.target.id} [label="{edge.kind.name}:{safe_label}{field}", color="{color}"];'
                )

        lines.append("}")
        dot_src = "\n".join(lines)

        if filename:
            with open(filename, "w", encoding="utf-8") as f:
                f.write(dot_src)
            logger.info("PDAG Graphviz dump written to %s", filename)

        return dot_src

    # -----------------------------------------------------------------------
    # Node factory for AST transformer
    # -----------------------------------------------------------------------
    def new_node(self) -> PDAGNode:
        """Allocate and register a new PDAG node."""
        node = PDAGNode(id=self._next_id)
        self._next_id += 1
        self.nodes.append(node)
        return node

    # -----------------------------------------------------------------------
    # Epsilon edge helper (optional)
    # -----------------------------------------------------------------------
    def add_epsilon_edge(self, src: PDAGNode, dst: PDAGNode):
        """Link nodes without consuming input (used for optional groups)."""
        edge = PDAGEdge(
            kind=EdgeKind.EPSILON,
            label="ε",
            parser=self._make_epsilon_parser(),
            field_name=None,
            target=dst,
            priority=0,
        )
        src.edges.append(edge)
        logger.debug("    Added epsilon edge: %s", edge)

    def _make_epsilon_parser(self):
        """Parser that consumes no input but transitions to next node."""
        def _parser(msg: str, pos: int):
            return ("", pos)
        return _parser

    def _iter_expr_tokens(self, expr):
        """Recursively yield tokens from SequenceExpr, AltExpr, or GroupExpr."""
        from grok_rule_tokens import SequenceExpr, AltExpr, GroupExpr

        if isinstance(expr, SequenceExpr):
            for part in expr.parts:
                yield from self._iter_expr_tokens(part)
        elif isinstance(expr, AltExpr):
            for branch in expr.options:
                yield from self._iter_expr_tokens(branch)
        elif hasattr(expr, "inner"):  # GroupExpr or similar
            yield from self._iter_expr_tokens(expr.inner)
        else:
            yield expr