"""Bounded exact language comparison for a restricted PCRE2 str/default-flags fragment.

No matching is performed with Python re. A small Thompson NFA represents the
recognized language. Product exploration uses a partition of the character
alphabet and abstains when a state budget is exhausted. No runtime PDAG code
depends on this module.
"""
from collections import deque
from dataclasses import dataclass, field
import re


# ASCII characters are distinct symbols. Non-ASCII symbols are disjoint UCP
# classes: decimal digit, other word, whitespace, and everything else.
# PCRE2 default str compilation enables UTF and UCP in pcre2.py 0.7.1.
_DIGIT = sum(1 << ord(c) for c in "0123456789") | (1 << 128)
_WORD = sum(1 << ord(c) for c in
            "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_") | _DIGIT | (1 << 129)
_SPACE = sum(1 << ord(c) for c in " \t\n\r\f\v") | (1 << 130)
_UNIVERSE = (1 << 132) - 1
_MAX_SOURCE = 4096
_MAX_STATES = 512
_MAX_REPEAT = 32
_MAX_DEPTH = 32
_MAX_PRODUCT = 2048


class Unsupported(ValueError):
    """Pattern lies outside the proof fragment or its construction budget."""


def _literal(char: str) -> int:
    if ord(char) >= 128:
        raise Unsupported("Non-ASCII literal")
    return 1 << ord(char)


class _Parser:
    def __init__(self, source: str):
        self.source = source
        self.i = 0

    def peek(self) -> str:
        return self.source[self.i:self.i + 1]

    def take(self) -> str:
        char = self.peek()
        if not char:
            raise Unsupported("Unexpected end")
        self.i += 1
        return char

    def parse(self, depth: int = 0):
        if depth > _MAX_DEPTH:
            raise Unsupported("Group nesting budget")
        options = [self.sequence(depth)]
        while self.peek() == "|":
            self.i += 1
            options.append(self.sequence(depth))
        return options[0] if len(options) == 1 else ("alt", tuple(options))

    def sequence(self, depth: int):
        parts = []
        while self.peek() and self.peek() not in ("|", ")"):
            atom = self.atom(depth)
            quantifier = self.peek()
            if quantifier in ("*", "+", "?"):
                self.i += 1
                lower = 1 if quantifier == "+" else 0
                upper = 1 if quantifier == "?" else None
            elif quantifier == "{":
                match = re.match(r"\{([0-9]{1,5})(?:,([0-9]{0,5}))?\}",
                                 self.source[self.i:])
                if not match:
                    raise Unsupported("Unsupported brace expression")
                self.i += match.end()
                lower = int(match[1])
                upper = lower if match[2] is None else int(match[2]) if match[2] else None
            else:
                parts.append(atom)
                continue
            if lower > _MAX_REPEAT or (upper is not None and
                                      (upper < lower or upper > _MAX_REPEAT)):
                raise Unsupported("Repetition budget")
            if self.peek() == "?":  # Lazy is language-equivalent in this fragment.
                self.i += 1
            elif self.peek() == "+":
                raise Unsupported("Possessive repetition")
            parts.append(("rep", atom, lower, upper))
        return ("seq", tuple(parts))

    def atom(self, depth: int):
        char = self.take()
        if char == "(":
            if self.source.startswith("?:", self.i):
                self.i += 2
            elif self.peek() in ("?", "*"):
                raise Unsupported("Special group")
            result = self.parse(depth + 1)
            if self.take() != ")":
                raise Unsupported("Unclosed group")
            return result
        if char == "[":
            return ("set", self.character_class())
        if char == "\\":
            return ("set", self.escape())
        if char in ".^$*+?{}]":
            raise Unsupported("Unsupported metacharacter")
        return ("set", _literal(char))

    def escape(self) -> int:
        char = self.take()
        if char in "dDwWsS":
            mask = {"d": _DIGIT, "w": _WORD, "s": _SPACE}[char.lower()]
            return _UNIVERSE ^ mask if char.isupper() else mask
        if char in "tnrf":
            return _literal({"t": "\t", "n": "\n", "r": "\r",
                             "f": "\f"}[char])
        if char in r"\.^$*+?{}[]()|-":
            return _literal(char)
        # Assertions, backreferences, control escapes, Unicode literals and
        # properties are not interpreted by this grammar.
        raise Unsupported("Unsupported escape")

    def class_item(self) -> int:
        char = self.take()
        if char == "\\":
            return self.escape()
        if char in "[]":
            raise Unsupported("Nested or unusual character class")
        return _literal(char)

    def character_class(self) -> int:
        negate = self.peek() == "^"
        if negate:
            self.i += 1
        result = 0
        while self.peek() and self.peek() != "]":
            start = self.class_item()
            if self.peek() == "-" and self.source[self.i + 1:self.i + 2] not in ("", "]"):
                self.i += 1
                end = self.class_item()
                if start.bit_count() != 1 or end.bit_count() != 1:
                    raise Unsupported("Class range endpoint")
                a, b = start.bit_length() - 1, end.bit_length() - 1
                if a > b or b >= 128:
                    raise Unsupported("Class range")
                result |= ((1 << (b - a + 1)) - 1) << a
            else:
                result |= start
        if self.take() != "]" or not result:
            raise Unsupported("Empty or invalid class")
        mask = _UNIVERSE ^ result if negate else result
        if not mask:
            raise Unsupported("Empty character language")
        return mask


@dataclass(slots=True)
class Automaton:
    start: int
    end: int
    edges: tuple[tuple[tuple[int, int], ...], ...]
    masks: frozenset[int]
    closures: tuple[int, ...] = field(init=False)
    symbols: tuple[int, ...] = field(init=False)
    _steps: dict[tuple[int, int], int] = field(default_factory=dict, repr=False)

    def __post_init__(self):
        closures = []
        for state in range(len(self.edges)):
            reached = 1 << state
            pending = [state]
            while pending:
                current = pending.pop()
                for mask, target in self.edges[current]:
                    bit = 1 << target
                    if mask == 0 and not reached & bit:
                        reached |= bit
                        pending.append(target)
            closures.append(reached)
        self.closures = tuple(closures)

        # Canonicalize symbols for this automaton so pair-specific alphabet
        # partitions can share a bounded transition cache during a registry build.
        masks = tuple(sorted(self.masks))
        representatives = {}
        symbols = []
        for index in range(132):
            symbol = 1 << index
            signature = tuple(bool(mask & symbol) for mask in masks)
            symbols.append(representatives.setdefault(signature, symbol))
        self.symbols = tuple(symbols)

    def advance(self, states: int, symbol: int) -> int:
        if not states:
            return 0
        symbol = self.symbols[symbol.bit_length() - 1]
        key = (states, symbol)
        cached = self._steps.get(key)
        if cached is not None:
            return cached
        result = 0
        pending = states
        while pending:
            bit = pending & -pending
            pending ^= bit
            for mask, target in self.edges[bit.bit_length() - 1]:
                if mask & symbol:
                    result |= self.closures[target]
        if len(self._steps) < 4096:
            self._steps[key] = result
        return result


class _Builder:
    def __init__(self):
        self.edges: list[list[tuple[int, int]]] = []
        self.masks: set[int] = set()

    def node(self) -> int:
        if len(self.edges) >= _MAX_STATES:
            raise Unsupported("NFA state budget")
        self.edges.append([])
        return len(self.edges) - 1

    def link(self, source: int, target: int, mask: int = 0):
        self.edges[source].append((mask, target))
        if mask:
            self.masks.add(mask)

    def fragment(self, expr):
        start, end = self.node(), self.node()
        kind = expr[0]
        if kind == "set":
            self.link(start, end, expr[1])
        elif kind == "seq":
            previous = start
            for part in expr[1]:
                a, b = self.fragment(part)
                self.link(previous, a)
                previous = b
            self.link(previous, end)
        elif kind == "alt":
            for part in expr[1]:
                a, b = self.fragment(part)
                self.link(start, a)
                self.link(b, end)
        else:
            _, inner, lower, upper = expr
            previous = start
            for _ in range(lower):
                a, b = self.fragment(inner)
                self.link(previous, a)
                previous = b
            if upper is None:
                self.link(previous, end)
                a, b = self.fragment(inner)
                self.link(previous, a)
                self.link(b, previous)
            else:
                for _ in range(upper - lower):
                    self.link(previous, end)
                    a, b = self.fragment(inner)
                    self.link(previous, a)
                    previous = b
                self.link(previous, end)
        return start, end


def compile_regular(source: str) -> Automaton | None:
    if len(source) > _MAX_SOURCE:
        return None
    # A pair of outer word boundaries is redundant for a nonempty language
    # containing only word characters under full-subject matching semantics.
    boundaries = source.startswith(r"\b") and source.endswith(r"\b")
    if boundaries:
        source = source[2:-2]
    try:
        parser = _Parser(source)
        expr = parser.parse()
        if parser.i != len(source):
            return None
        builder = _Builder()
        start, end = builder.fragment(expr)
        automaton = Automaton(start, end, tuple(map(tuple, builder.edges)),
                              frozenset(builder.masks))
        if boundaries and (automaton.closures[start] & (1 << end) or
                           any(mask & ~_WORD for mask in automaton.masks)):
            return None
        return automaton
    except (Unsupported, RecursionError):
        return None


def _alphabet(left: Automaton, right: Automaton) -> tuple[int, ...]:
    # Refine the partition until all supported predicates are constant on
    # every cell; one representative bit per cell is sufficient.
    partition = [_UNIVERSE]
    for mask in sorted(left.masks | right.masks):
        refined = []
        for cell in partition:
            if cell & mask:
                refined.append(cell & mask)
            if cell & ~mask:
                refined.append(cell & ~mask)
        partition = refined
    return tuple(cell & -cell for cell in partition)


def compare_regular(left: Automaton | None, right: Automaton | None) -> str:
    """Return a proven relation, or UNKNOWN if comparison cannot be completed."""
    if left is None or right is None:
        return "UNKNOWN"
    symbols = _alphabet(left, right)
    initial = (left.closures[left.start], right.closures[right.start])
    pending = deque((initial,))
    visited = {initial}
    only_left = only_right = common = False
    while pending:
        a, b = pending.popleft()
        accept_a, accept_b = bool(a & (1 << left.end)), bool(b & (1 << right.end))
        only_left |= accept_a and not accept_b
        only_right |= accept_b and not accept_a
        common |= accept_a and accept_b
        if only_left and only_right and common:
            return "OVERLAPPING"
        for symbol in symbols:
            next_pair = (left.advance(a, symbol), right.advance(b, symbol))
            if next_pair not in visited:
                if len(visited) >= _MAX_PRODUCT:
                    return "UNKNOWN"
                visited.add(next_pair)
                pending.append(next_pair)
    if not only_left and not only_right:
        return "EQUIVALENT"
    if not only_left:
        return "STRICT_SUBSET"
    if not only_right:
        return "STRICT_SUPERSET"
    return "OVERLAPPING" if common else "DISJOINT"
