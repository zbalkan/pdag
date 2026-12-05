"""Expand Grok rules into complete PCRE2 expressions before graph construction.

The classifier distinguishes base and complex definitions; entrypoints are
selected independently. This compiler does not split expressions or choose
inter-rule precedence.
Capture references and other constructs that cannot be safely relocated are
rejected rather than silently rewritten into a different language.
"""
from collections.abc import Mapping
from dataclasses import dataclass
import re

import pcre2

from regex_transition import Capture


_REFERENCE = re.compile(r"%\{([A-Za-z0-9_]+)(?::([^}:]+)(?::([^}:]+))?)?\}")
_NATIVE = re.compile(r"\(\?(?:P?<([^<>=!\s]+)>|'([^'\s]+)')")
_BARE_FIELD = re.compile(r"[A-Za-z0-9_@.-]+")
_BRACKET_FIELD = re.compile(r"(?:\[[^\[\]:\s]+\])+")
_OPTION = re.compile(r"\(\?[imsU-]+([:)])")
_GROUP = re.compile(r"\(\?(?:[:>=!]|<[=!])")
_MAX_DEPTH = 64
_MAX_SOURCE = 1_000_000


@dataclass(frozen=True, slots=True)
class CompiledRule:
    name: str
    source: str
    captures: tuple[Capture, ...]
    pattern: pcre2.Pattern


def _field_path(field: str) -> tuple[str, ...]:
    if _BARE_FIELD.fullmatch(field):
        return (field,)
    if _BRACKET_FIELD.fullmatch(field):
        return tuple(re.findall(r"\[([^\[\]]+)\]", field))
    raise ValueError(f"Invalid extraction field: {field!r}")


def _escape_end(source: str, i: int, *, in_class: bool = False) -> int:
    if i + 1 == len(source):
        raise ValueError("Trailing regex escape")
    kind = source[i + 1]
    if kind == "Q":
        end = source.find(r"\E", i + 2)
        if end < 0:
            raise ValueError("Unterminated quoted regex literal")
        return end + 2
    if not in_class and (kind in "123456789gkK"):
        raise ValueError("Unsupported capture reference or match-start reset")
    if kind == "c":
        if i + 2 == len(source):
            raise ValueError("Incomplete control escape")
        return i + 3
    # The pinned binding enables PCRE2_ALT_BSUX: \x consumes exactly two
    # hexadecimal digits, or denotes literal x. In particular, \x{...}
    # does not introduce a lexical island; braces can contain active syntax.
    if kind in "xu":
        digits = 2 if kind == "x" else 4
        end = i + 2 + digits
        if re.fullmatch(r"[0-9A-Fa-f]{"+str(digits)+"}", source[i+2:end]):
            return end
        return i + 2
    if kind in "opPN" and source.startswith("{", i + 2):
        end = source.find("}", i + 3)
        if end < 0:
            raise ValueError("Unterminated braced regex escape")
        return end + 1
    return i + 2


def _class_end(source: str, i: int) -> int:
    j = i + 1
    if source.startswith("^", j):
        j += 1
    if source.startswith("]", j):
        j += 1
    while j < len(source):
        if source[j] == "\\":
            j = _escape_end(source, j, in_class=True)
        elif source.startswith(("[:", "[.", "[="), j):
            closing = source[j + 1] + "]"
            end = source.find(closing, j + 2)
            if end < 0:
                raise ValueError("Unterminated POSIX character class")
            j = end + 2
        elif source[j] == "]":
            return j + 1
        else:
            j += 1
    raise ValueError("Unterminated regex character class")


def semantic_source(source: str) -> str:
    """Project extraction groups from a validated, expanded compiler source.

    Capture references, conditionals and capture-dependent constructs are
    excluded by the compiler. Preserve all other regex syntax, including
    options and lexical islands. This is a textual-language proof input,
    not an executable extraction expression or a decomposition proof.
    """
    parts = []
    i = 0
    while i < len(source):
        if source[i] == "\\":
            end = _escape_end(source, i)
        elif source[i] == "[":
            end = _class_end(source, i)
        elif source.startswith("(?#", i):
            end = source.index(")", i + 3) + 1
        elif (capture := _NATIVE.match(source, i)) is not None:
            parts.append("(?:")
            i = capture.end()
            continue
        else:
            end = i + 1
        parts.append(source[i:end])
        i = end
    return "".join(parts)


class GrokRuleCompiler:
    """Compile one whole rule using deterministic, occurrence-local captures."""

    def __init__(self, base_patterns: Mapping[str, str],
                 complex_patterns: Mapping[str, str]):
        if base_patterns.keys() & complex_patterns.keys():
            raise ValueError("Base and complex definition names overlap")
        self._definitions = dict(base_patterns) | dict(complex_patterns)

    def compile_rule(self, name: str, *, jit: bool = True) -> CompiledRule:
        captures: list[Capture] = []
        active: list[str] = []

        def capture_group(field: str, conversion: str | None) -> str:
            path = _field_path(field)
            if conversion not in (None, "string", "int", "float"):
                raise ValueError(f"Unsupported field conversion: {conversion!r}")
            group = f"g{len(captures)}"
            captures.append(Capture(group, path, conversion))
            return f"(?<{group}>"

        def expand(current: str) -> str:
            if current in active:
                raise ValueError("Cyclic Grok reference: " +
                                 " -> ".join([*active, current]))
            if current not in self._definitions:
                raise ValueError(f"Undefined Grok reference: {current}")
            if len(active) >= _MAX_DEPTH:
                raise ValueError("Grok reference depth limit exceeded")
            active.append(current)
            try:
                return rewrite(self._definitions[current])
            finally:
                active.pop()

        def rewrite(source: str) -> str:
            parts: list[str] = []
            size = depth = i = 0

            def append(part: str) -> None:
                nonlocal size
                size += len(part)
                if size > _MAX_SOURCE:
                    raise ValueError("Expanded Grok source limit exceeded")
                parts.append(part)

            while i < len(source):
                char = source[i]
                if char == "\\":
                    end = _escape_end(source, i)
                elif char == "[":
                    end = _class_end(source, i)
                elif source.startswith("(?#", i):
                    close = source.find(")", i + 3)
                    if close < 0:
                        raise ValueError("Unterminated regex comment")
                    end = close + 1
                elif source.startswith("%{", i):
                    reference = _REFERENCE.match(source, i)
                    if reference is None:
                        raise ValueError("Invalid Grok reference")
                    motif, field, conversion = reference.groups()
                    opener = "(?:" if field is None else capture_group(field, conversion)
                    append(opener + expand(motif) + ")")
                    i = reference.end()
                    continue
                elif char == "(":
                    native = _NATIVE.match(source, i)
                    if native is not None:
                        append(capture_group(native[1] or native[2], None))
                        depth += 1
                        i = native.end()
                        continue
                    if source.startswith("(?", i):
                        option = _OPTION.match(source, i)
                        group = _GROUP.match(source, i)
                        if option is not None:
                            if option[1] == ":":
                                depth += 1
                            end = option.end()
                        elif group is not None:
                            depth += 1
                            end = group.end()
                        else:
                            raise ValueError("Unsupported regex group or inline option")
                    elif source.startswith("(*", i):
                        raise ValueError("Unsupported regex directive or control verb")
                    else:
                        depth += 1
                        end = i + 1
                elif char == ")":
                    if depth == 0:
                        raise ValueError("Unbalanced regex group")
                    depth -= 1
                    end = i + 1
                else:
                    end = i + 1
                append(source[i:end])
                i = end
            if depth:
                raise ValueError("Unbalanced regex group")
            return "".join(parts)

        try:
            source = expand(name)
            pattern = pcre2.compile(source, jit=jit)
        except (ValueError, pcre2.PatternError) as exc:
            raise ValueError(f"Cannot compile Grok rule {name}: {exc}") from exc
        return CompiledRule(name, source, tuple(captures), pattern)
