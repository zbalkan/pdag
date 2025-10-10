from __future__ import annotations
from dataclasses import dataclass
from typing import Union


@dataclass
class LiteralToken:
    text: str
    def __repr__(self):
        return f"Literal({self.text!r})"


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
    def __repr__(self):
        return f"RuleRef({self.rule_name}:{self.field_name})" if self.field_name else f"RuleRef({self.rule_name})"


@dataclass
class SequenceExpr:
    parts: list[LiteralToken | MotifToken | RuleRefToken | GroupExpr | AltExpr]
    def __repr__(self):
        return "Seq[" + ", ".join(map(repr, self.parts)) + "]"


@dataclass
class AltExpr:
    options: list[SequenceExpr]
    def __repr__(self):
        return "Alt[" + " | ".join(map(repr, self.options)) + "]"


@dataclass
class GroupExpr:
    inner: SequenceExpr | AltExpr
    quantifier: str | None = None
    def __repr__(self):
        q = self.quantifier if self.quantifier else ""
        return f"Group({repr(self.inner)}{q})"


@dataclass
class RuleEntry:
    name: str
    raw_pattern: str
    expr_tree: SequenceExpr | AltExpr | GroupExpr
    def __repr__(self):
        return f"RuleEntry({self.name!r}, {repr(self.expr_tree)})"
