from dataclasses import dataclass, field
from typing import Callable, Optional, Pattern
import regex

@dataclass
class GrokType:
    """
    Represents a Grok base pattern or alias.
    Faithful to liblognorm's 'parser object' concept.

    Attributes:
        name: Symbolic identifier (e.g. 'WORD', 'IP').
        pattern: Raw regex or Grok-style pattern body.
        parser_func: Callable performing regex match (returns (text, endpos) or None).
        priority: Computed specificity score.
        is_alias: Whether this is an alias referencing another type.
        target: Referenced type name (if alias).
        compiled_re: Cached compiled regex (for validation or reuse).
    """
    name: str
    pattern: str
    parser_func: Callable[[str, int], Optional[tuple[str, int]]]
    priority: int
    is_alias: bool = False
    target: Optional[str] = None
    compiled_re: regex.Pattern[str] = field(init=False, repr=False)

    def __post_init__(self):
        try:
            self.compiled_re = regex.compile(self.pattern)
        except Exception as e:
            raise ValueError(f"Invalid regex for type '{self.name}': {e}")

    def match(self, text: str, pos: int = 0) -> Optional[tuple[str, int]]:
        """
        Try to match pattern at given position.
        Returns (matched_text, end_pos) if matched, else None.
        """
        m = self.compiled_re.match(text, pos)
        if not m:
            return None
        return (m.group(0), m.end())

    def describe(self) -> str:
        """Human-readable summary for debugging."""
        alias_info = f" (alias → {self.target})" if self.is_alias else ""
        return f"GrokType[{self.name}]{alias_info}, priority={self.priority}"
