from dataclasses import dataclass

@dataclass
class LiteralToken:
    text: str
    def __repr__(self): return f"Literal({self.text!r})"

@dataclass
class MotifToken:
    type_name: str
    field_name: str | None = None
    def __repr__(self):
        return f"Motif({self.type_name}:{self.field_name})" if self.field_name else f"Motif({self.type_name})"

@dataclass
class RuleRefToken:
    rule_name: str
    field_name: str | None = None

IntermediateToken = LiteralToken | MotifToken | RuleRefToken

@dataclass
class SequenceExpr:
    parts: list[IntermediateToken]
    def __repr__(self): return "Seq[" + ", ".join(map(repr, self.parts)) + "]"

    def iter_tokens(self):
        """Yield all tokens in this sequence."""
        for p in self.parts:
            yield p

@dataclass
class AltExpr:
    options: list[SequenceExpr]
    def __repr__(self): return "Alt[" + " | ".join(map(repr, self.options)) + "]"

    def iter_tokens(self):
        """
        Yield tokens for all branches sequentially.
        PDAG builder does not distinguish alternations here;
        flattening preserves rule structure equivalently.
        """
        for seq in self.options:
            yield from seq.iter_tokens()

@dataclass
class RuleEntry:
    name: str
    raw_pattern: str
    expr_tree: SequenceExpr | AltExpr

