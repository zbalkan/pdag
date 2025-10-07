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
class SequenceExpr:
    parts: list[LiteralToken | MotifToken]
    def __repr__(self): return "Seq[" + ", ".join(map(repr, self.parts)) + "]"

@dataclass
class AltExpr:
    options: list[SequenceExpr]
    def __repr__(self): return "Alt[" + " | ".join(map(repr, self.options)) + "]"

@dataclass
class RuleEntry:
    name: str
    raw_pattern: str
    expr_tree: SequenceExpr | AltExpr
