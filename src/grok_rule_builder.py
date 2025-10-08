import regex
from dataclasses import field

from grok_rule_tokens import (
    LiteralToken,
    MotifToken,
    RuleRefToken,
    SequenceExpr,
    AltExpr,
    GroupExpr,
    RuleEntry,
)
from grok_type import GrokType

class GrokRuleBuilder:
    """
    Converts Grok-style patterns into structured ASTs (RuleEntry objects).
    Preserves grouping, alternation, and deferred references for PDAG translation.
    """

    type_registry: dict[str, GrokType] | None = None
    rules: dict[str, RuleEntry] = field(default_factory=dict)

    MOTIF_PATTERN = regex.compile(r"%{([\w]+)(?::([\w\[\]\.]+))?(?::([\w]+))?}")

    def __init__(self, type_registry: dict[str, GrokType]) -> None:
        self.type_registry = type_registry

    def add_rule(self, name: str, pattern: str):
        expr_tree = self._parse_rule_expression(pattern.strip())
        self.rules[name] = RuleEntry(name=name, raw_pattern=pattern, expr_tree=expr_tree)

    def build_entries(self) -> dict[str, RuleEntry]:
        for rule in self.rules.values():
            rule.expr_tree = self._resolve_rule_references(rule.expr_tree)
        return self.rules

    def _parse_rule_expression(self, body: str):
        """
        Parse a rule body into an AST node.
        Supports top-level and nested alternations and groups.
        """
        body = body.strip()
        # Detect quantifier at the end
        quantifier = None
        if len(body) > 1 and body[-1] in "?*+" and body.startswith("(?:"):
            quantifier = body[-1]
            body = body[:-1]

        # Handle group expression
        if body.startswith("(?:") and body.endswith(")"):
            inner = body[3:-1]
            branches = self._split_alternatives(inner)
            inner_expr = (
                AltExpr([self._parse_sequence(b) for b in branches])
                if len(branches) > 1
                else self._parse_sequence(branches[0])
            )
            return GroupExpr(inner_expr, quantifier)

        # Handle top-level alternation
        branches = self._split_alternatives(body)
        if len(branches) > 1:
            return AltExpr([self._parse_sequence(b) for b in branches])
        return self._parse_sequence(branches[0])

    def _split_alternatives(self, body: str) -> list[str]:
        """
        Split a Grok pattern by top-level '|' while respecting parentheses and %{...}.
        """
        parts, buf = [], []
        depth_paren, depth_grok = 0, 0
        i = 0
        while i < len(body):
            if body[i:i+2] == "%{":
                depth_grok += 1
                buf.append("%{")
                i += 2
                continue

            ch = body[i]
            if ch == "|" and depth_paren == 0 and depth_grok == 0:
                parts.append("".join(buf).strip())
                buf = []
            else:
                if ch == "(":
                    depth_paren += 1
                elif ch == ")" and depth_paren > 0:
                    depth_paren -= 1
                elif ch == "}" and depth_grok > 0:
                    depth_grok -= 1
                buf.append(ch)
            i += 1
        if buf:
            parts.append("".join(buf).strip())
        return parts or [body]

    def _parse_sequence(self, body: str) -> SequenceExpr:
        tokens = []
        pos = 0
        for match in self.MOTIF_PATTERN.finditer(body):
            start, end = match.span()
            if start > pos:
                literal = body[pos:start]
                if literal:
                    tokens.append(LiteralToken(literal))
            type_name, field_name, _ = match.groups()
            if type_name in (self.type_registry or {}):
                tokens.append(MotifToken(type_name, field_name))
            elif type_name in self.rules:
                tokens.append(RuleRefToken(type_name, field_name))
            else:
                tokens.append(RuleRefToken(type_name, field_name))
            pos = end

        if pos < len(body):
            literal = body[pos:]
            if literal:
                tokens.append(LiteralToken(literal))
        return SequenceExpr(tokens)

    def _resolve_rule_references(
        self,
        expr: SequenceExpr| AltExpr | GroupExpr
    ) -> SequenceExpr| AltExpr | GroupExpr:
        """
        Replace RuleRefTokens with referenced rule ASTs after all rules are loaded.
        Returns a new node preserving type consistency.
        """
        if isinstance(expr, AltExpr):
            resolved_options: list[SequenceExpr] = []
            for opt in expr.options:
                resolved_opt = self._resolve_rule_references(opt)
                # ensure correct type — wrap group/alt into a SequenceExpr if needed
                if isinstance(resolved_opt, SequenceExpr):
                    resolved_options.append(resolved_opt)
                else:
                    resolved_options.append(SequenceExpr(parts=[resolved_opt]))
            return AltExpr(options=resolved_options)

        elif isinstance(expr, GroupExpr):
            resolved_inner = self._resolve_rule_references(expr.inner)
            # enforce type narrowing
            if not isinstance(resolved_inner, (SequenceExpr, AltExpr)):
                resolved_inner = SequenceExpr(parts=[resolved_inner])
            return GroupExpr(inner=resolved_inner, quantifier=expr.quantifier)

        elif isinstance(expr, SequenceExpr):
            resolved_parts = []
            for token in expr.parts:
                if isinstance(token, RuleRefToken):
                    if token.rule_name not in self.rules:
                        raise RuntimeError(f"Unknown rule reference: {token.rule_name}")
                    ref_expr = self.rules[token.rule_name].expr_tree
                    resolved_parts.append(self._resolve_rule_references(ref_expr))
                else:
                    resolved_parts.append(token)
            return SequenceExpr(parts=resolved_parts)

        else:
            return expr