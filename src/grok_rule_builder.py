"""
grok_rule_builder.py — builds structured RuleEntry objects
from Grok-style rule definitions.

Faithful to liblognorm’s “parser object list” semantics but extended
to support full Grok alternation and literal preservation.
"""

from __future__ import annotations
import regex
from dataclasses import dataclass, field

from grok_rule_tokens import (
    IntermediateToken,
    LiteralToken,
    MotifToken,
    RuleRefToken,
    SequenceExpr,
    AltExpr,
    RuleEntry,
)
from grok_type import GrokType


@dataclass
class GrokRuleBuilder:
    """
    Converts Grok-style pattern bodies into intermediate representation trees.
    Handles sequencing, alternation, literals, and motif extraction.

    Output is a mapping of rule name → RuleEntry(expr_tree).
    """
    type_registry: dict[str, GrokType] | None = None
    rules: dict[str, RuleEntry] = field(default_factory=dict)

    MOTIF_PATTERN = regex.compile(r"%{([\w]+)(?::([\w\[\]\.]+))?(?::([\w]+))?}")

    def __init__(self, type_registry: dict[str, GrokType]):
        self.type_registry = type_registry
        self.rules = {}

    # ----------------------------------------------------------------------
    # Public API
    # ----------------------------------------------------------------------
    def add_rule(self, name: str, pattern: str):
        """Parse a Grok rule string into a RuleEntry and register it."""
        expr_tree = self._parse_rule_expression(pattern)
        self.rules[name] = RuleEntry(
            name=name,
            raw_pattern=pattern,
            expr_tree=expr_tree,
        )

    def build_entries(self) -> dict[str, RuleEntry]:
        """Resolve deferred rule references after all have been parsed."""
        for rule in self.rules.values():
            rule.expr_tree = self._resolve_rule_references(rule.expr_tree)
        return self.rules

    # ----------------------------------------------------------------------
    # Internal parsing helpers
    # ----------------------------------------------------------------------
    def _parse_rule_expression(self, body: str) -> SequenceExpr | AltExpr:
        """
        Main parser: turns a rule body into a structured expression tree.
        Supports top-level alternations separated by |, e.g.:
            "%{IP:src}|%{HOSTNAME:src}"
        """
        branches = self._split_alternatives(body)
        if len(branches) > 1:
            return AltExpr(options=[self._parse_sequence(b) for b in branches])
        return self._parse_sequence(branches[0])

    def _split_alternatives(self, body: str) -> list[str]:
        """
        Splits a Grok pattern into a flat list of alternatives.
        It handles top-level '|' separators and also unpacks
        alternatives from within non-capturing groups like '(?:...)'.

        Example:
            "foo %{IP}|%{HOSTNAME}" → ["foo %{IP}", "%{HOSTNAME}"]
            "(?:%{IPV6}|%{IPV4})" → ["%{IPV6}", "%{IPV4}"]
            "%{IPORHOST}" → ["%{IPORHOST}"]
        """
        # Check if the entire pattern is a single non-capturing group
        if body.startswith("(?:") and body.endswith(")"):
            # Extract the content inside the group
            inner_content = body[3:-1]
            # Recursively call the function on the inner content
            # This allows handling nested groups if ever needed
            return self._split_alternatives(inner_content)

        # If not a group, proceed with the original splitting logic
        parts, buf = [], []
        depth_paren, depth_grok = 0, 0
        i = 0
        while i < len(body):
            if body[i:i+2] == '%{':
                buf.append('%{')
                depth_grok += 1
                i += 2
                continue

            ch = body[i]

            # Split on | only if we are at the top level
            if ch == '|' and depth_paren == 0 and depth_grok == 0:
                parts.append("".join(buf).strip())
                buf = []
            else:
                if ch == '(':
                    depth_paren += 1
                elif ch == ')' and depth_paren > 0:
                    depth_paren -= 1
                elif ch == '}' and depth_grok > 0:
                    depth_grok -= 1
                buf.append(ch)
            
            i += 1

        if buf:
            parts.append("".join(buf).strip())
        return [p for p in parts if p]

    def _parse_sequence(self, body: str) -> SequenceExpr:
        tokens: list[IntermediateToken] = []
        pos = 0

        for match in self.MOTIF_PATTERN.finditer(body):
            start, end = match.span()

            # Capture literal before motif
            if start > pos:
                literal = body[pos:start]
                if literal:
                    tokens.append(LiteralToken(text=literal))

            type_name, field_name, _ = match.groups()

            # ---- type existence validation ----
            if self.type_registry is None:
                raise RuntimeError('Type registry cannot be None')
            
            if type_name in self.type_registry: # Use the types in the type registry.
                tokens.append(MotifToken(type_name=type_name, field_name=field_name))
            elif type_name in self.rules:
                # Delay resolution until all rules are defined
                tokens.append(RuleRefToken(rule_name=type_name, field_name=field_name))
            else:
                # Defer resolution for forward references too
                tokens.append(RuleRefToken(rule_name=type_name, field_name=field_name))
            pos = end

        # Trailing literal
        if pos < len(body):
            literal = body[pos:]
            if literal:
                tokens.append(LiteralToken(text=literal))

        tokens = self._normalize_concatenation(tokens)
        return SequenceExpr(parts=tokens)

    def _resolve_rule_references(self, expr):
        if isinstance(expr, AltExpr):
            expr.options = [self._resolve_rule_references(opt) for opt in expr.options]
            return expr

        if isinstance(expr, SequenceExpr):
            resolved_parts = []
            for token in expr.parts:
                if isinstance(token, RuleRefToken):
                    if token.rule_name not in self.rules:
                        raise RuntimeError(f"Unknown rule reference: {token.rule_name}")
                    entry = self.rules[token.rule_name]
                    for nested in entry.expr_tree.iter_tokens():
                        if isinstance(nested, MotifToken):
                            nested.field_name = self._compose_field_name(token.field_name, nested.field_name)
                        resolved_parts.append(nested)
                else:
                    resolved_parts.append(token)
            expr.parts = resolved_parts
        return expr

    def _compose_field_name(self, outer: str | None, inner: str | None) -> str | None:
        """Reuses your existing logic for merging field names."""
        if not inner:
            return outer
        if not outer:
            return inner
        return f"{outer}.{inner}" if not outer.endswith("]") else f"{outer}{inner}"

    def _normalize_concatenation(
        self, tokens: list[IntermediateToken]
    ) -> list[IntermediateToken]:
        """
        Inserts explicit empty-literal tokens when two motifs are adjacent
        without a literal separator. This preserves sequencing semantics.
        """
        normalized: list[IntermediateToken] = []
        for i, t in enumerate(tokens):
            normalized.append(t)
            if (
                i < len(tokens) - 1
                and isinstance(t, MotifToken)
                and isinstance(tokens[i + 1], MotifToken)
            ):
                normalized.append(LiteralToken(text=""))
        return normalized

    def validate_references(self, type_registry: dict[str, object]):
        """
        Warn if any motif references unknown types.
        """
        for rule in self.rules.values():
            for token in self._iter_motifs(rule.expr_tree):
                if token.type_name not in type_registry:
                    print(f"[WARN] Unknown type referenced: {token.type_name}")

    def _iter_motifs(self, expr: SequenceExpr | AltExpr):
        """Internal helper: iterate all motifs in expression tree."""
        if isinstance(expr, AltExpr):
            for branch in expr.options:
                yield from self._iter_motifs(branch)
        elif isinstance(expr, SequenceExpr):
            for part in expr.parts:
                if isinstance(part, MotifToken):
                    yield part
