from grok_rule_tokens import AltExpr, GroupExpr, LiteralToken, MotifToken, RuleEntry, SequenceExpr
from pdag import PDAG, EdgeKind, PDAGEdge, PDAGNode


class ASTtoPDAGTransformer:
    def __init__(self, pdag: PDAG):
        self.pdag = pdag

    def insert_rule(self, rule_entry: RuleEntry):
        """Traverse AST and insert into PDAG."""
        start_node = self.pdag.root
        end_node = self._emit_expr(rule_entry.expr_tree, start_node)
        end_node.terminal = True

    def _emit_expr(self, expr, current: PDAGNode) -> PDAGNode:
        if isinstance(expr, SequenceExpr):
            for part in expr.parts:
                current = self._emit_expr(part, current)
            return current

        elif isinstance(expr, AltExpr):
            for branch in expr.options:
                branch_end = self._emit_expr(branch, current)
                branch_end.terminal = True
            return current  # all branches start from same parent

        elif isinstance(expr, GroupExpr):
            group_end = self._emit_expr(expr.inner, current)
            if expr.quantifier in ("?", "*"):
                # Optional: direct epsilon edge
                current.terminal = current.terminal or group_end.terminal
            if expr.quantifier in ("*", "+"):
                # Loop back
                self.pdag._redirect_edges(group_end, current)
            return group_end

        elif isinstance(expr, LiteralToken):
            return self._emit_literal(expr.text, current)

        elif isinstance(expr, MotifToken):
            return self._emit_motif(expr.type_name, expr.field_name, current)

        else:
            raise TypeError(f"Unsupported node type: {type(expr).__name__}")

    def _emit_literal(self, text: str, current: PDAGNode) -> PDAGNode:
        next_node = PDAGNode(id=self.pdag._next_id)
        self.pdag._next_id += 1
        parser = self.pdag._make_literal_parser(text)
        edge = PDAGEdge(
            kind=EdgeKind.LITERAL,
            label=text,
            parser=parser,
            field_name=None,
            target=next_node,
            priority=len(text) * 1000,
        )
        current.edges.append(edge)
        self.pdag.nodes.append(next_node)
        return next_node

    def _emit_motif(self, type_name: str, field: str | None, current: PDAGNode) -> PDAGNode:
        next_node = PDAGNode(id=self.pdag._next_id)
        self.pdag._next_id += 1
        gtype = self.pdag.type_registry[type_name]
        edge = PDAGEdge(
            kind=EdgeKind.MOTIF,
            label=type_name,
            parser=gtype.parser_func,
            field_name=field,
            target=next_node,
            priority=gtype.priority,
        )
        current.edges.append(edge)
        self.pdag.nodes.append(next_node)
        return next_node
