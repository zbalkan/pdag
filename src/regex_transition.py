"""PCRE2 composite matcher qualification.

Only terminal composites are exposed here. Independent prefix splitting is
not inferred: the rule compiler must prove a safe boundary before splitting.
"""
from collections.abc import Iterator
from dataclasses import dataclass
import math
import re

import pcre2

from normalization_graph import Assignment, Candidate, FieldPath, Matcher, Scalar


@dataclass(frozen=True, slots=True)
class Capture:
    group: str
    path: FieldPath
    conversion: str | None = None


class NormalizationResourceError(RuntimeError):
    """A normalization resource budget was exceeded, not a rejected candidate."""


# CPython's minimum nonzero decimal conversion limit is 640 digits.
# Keep the accepted integer domain independent of the host's configured limit.
_MAX_INTEGER_DIGITS = 640
_INTEGER = re.compile(r"[+-]?[0-9]+")
_FLOAT = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def convert(value: str, conversion: str | None) -> Scalar:
    if conversion is None or conversion == "string":
        return value
    if conversion == "int" and _INTEGER.fullmatch(value):
        if len(value.lstrip("+-")) > _MAX_INTEGER_DIGITS:
            raise NormalizationResourceError("Integer field exceeds 640 decimal digits")
        return int(value)
    if conversion == "float" and _FLOAT.fullmatch(value):
        result = float(value)
        if math.isfinite(result):
            return result
    raise ValueError(f"Invalid {conversion} field value")


def terminal_regex_matcher(source: str, captures: tuple[Capture, ...] = ()) -> Matcher:
    """Compile a dependent suffix ending at the end of the original subject.

    PCRE2 resolves internal greedy/lazy alternatives. Failed conversion rejects
    this match result; other internal capture assignments are not enumerated.
    That limitation must be addressed before general Grok compiler integration.
    """
    pattern = pcre2.compile(source)
    for capture in captures:
        if capture.group not in pattern.groupindex:
            raise ValueError(f"Unknown capture group: {capture.group}")
        if not capture.path or any(not part for part in capture.path):
            raise ValueError("Invalid capture path")
        if capture.conversion not in (None, "string", "int", "float"):
            raise ValueError(f"Unsupported field conversion: {capture.conversion}")

    def match(text: str, offset: int) -> Iterator[Candidate]:
        matched = pattern.fullmatch(text, offset)
        if matched is None:
            return
        assignments: list[Assignment] = []
        for capture in captures:
            value = matched.group(capture.group)
            if value is None:
                continue
            try:
                converted = convert(value, capture.conversion)
            except ValueError:
                return
            assignments.append((capture.path, converted))
        yield Candidate(matched.end(), tuple(assignments))

    return match
