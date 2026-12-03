"""Test-only whole-expression oracle for explicitly expanded Grok rules.

No graph, priority registry, rule compiler or production matcher is used.
The caller supplies independently expanded PCRE2 source and capture metadata.
Conversion policy is shared with production; nested assignment validation is
independent. The callout mode is intentionally restricted, not a general
instrumenter for arbitrary PCRE2 syntax.
"""
from collections.abc import Iterator, Mapping
import re

import pcre2

from regex_transition import Capture, convert


# Conservative exclusions for instrumentation: explicit callouts, verbs and
# directives, recursion/subroutines, match-start reset, and duplicate-name
# mode. False positives are acceptable in this test-only reference mode.
_UNSUPPORTED = re.compile(
    r"\(\*|\(\?C|\(\?R|\(\?&|\(\?P>|\(\?[+-]?[0-9]"
    r"|\\g[<']|\\K|\(\?[imsxJUanr-]*J"
)


class CompleteRule:
    """One explicitly expanded rule; no inter-rule precedence is implied."""

    def __init__(self, source: str, captures: tuple[Capture, ...] = (),
                 *, jit: bool = True):
        self.captures = tuple(captures)
        self.pattern = pcre2.compile(source, jit=jit)
        for capture in self.captures:
            if capture.group not in self.pattern.groupindex:
                raise ValueError(f"Unknown reference capture: {capture.group}")
            if not capture.path or any(not part for part in capture.path):
                raise ValueError("Invalid reference field path")
            if capture.conversion not in (None, "string", "int", "float"):
                raise ValueError("Unsupported reference conversion")
        self.valid_pattern = None
        if not _UNSUPPORTED.search(source):
            # A noncapturing wrapper preserves capture numbering and ensures
            # every top-level alternative reaches the terminal callout.
            # \z prevents rejection/acceptance of partial candidates.
            self.valid_pattern = pcre2.compile(
                "(?:" + source + r")\z(?C1)", flags=pcre2.NOOPT, jit=jit,
                callout=self._validate
            )

    def first_regex_match(self, text: str):
        """Return the ordinary first textual full match, including captures."""
        return self.pattern.fullmatch(text)

    def extract(self, match) -> dict | None:
        """Return the record, or None for a failed conversion or conflict."""
        record = {}
        for capture in self.captures:
            raw = match.group(capture.group)
            if raw is None:
                continue
            try:
                value = convert(raw, capture.conversion)
            except ValueError:
                return None
            current = record
            for part in capture.path[:-1]:
                child = current.setdefault(part, {})
                if not isinstance(child, dict):
                    return None
                current = child
            key = capture.path[-1]
            if key in current:
                previous = current[key]
                if type(previous) is not type(value) or previous != value:
                    return None
            else:
                current[key] = value
        return record

    def _validate(self, block):
        return (pcre2.CalloutReturn.FAIL if self.extract(block) is None
                else pcre2.CalloutReturn.PASS)

    def first_valid_record(self, text: str) -> dict | None:
        """Allow PCRE2 to backtrack after extraction rejects a full match."""
        if self.valid_pattern is None:
            raise ValueError("Unsupported PCRE2 construct for reference callout mode")
        matched = self.valid_pattern.fullmatch(text)
        if matched is None:
            return None
        record = self.extract(matched)
        if record is None:
            raise AssertionError("Terminal callout accepted an invalid record")
        return record


def matching_rules(rules: Mapping[str, CompleteRule],
                   text: str) -> Iterator[tuple[str, dict]]:
    """Enumerate all extraction-valid rules; do not select a preferred rule."""
    for name in sorted(rules):
        record = rules[name].first_valid_record(text)
        if record is not None:
            yield name, record
