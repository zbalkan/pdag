"""Interpreted PCRE2 continuation matcher for validated compiler expressions."""
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass

import pcre2

from normalization_graph import Candidate
from regex_transition import Capture, NormalizationResourceError, convert


@dataclass(slots=True)
class SearchBudget:
    """Invocation-local limits shared by all matchers in one search."""

    max_events: int = 100_000
    max_depth: int = 32
    max_calls: int = 100_000
    events: int = 0
    depth: int = 0
    calls: int = 0


class ContinuationMatcher:
    """Visit candidates in native order, exhausting each continuation first.

    Accept only compiler-validated sources. The callback never escapes into
    native code with an exception. No nested JIT or eager candidate buffering.
    """

    def __init__(self, source: str, captures: tuple[Capture, ...] = (),
                 *, terminal: bool = False):
        self._active = ContextVar("continuation_callback")
        self._pattern = pcre2.compile(
            "(?:" + source + ")" + (r"\z" if terminal else "") + r"(?C1)",
            flags=pcre2.NOOPT, jit=False, callout=self._dispatch
        )
        fields = []
        for capture in captures:
            if capture.group not in self._pattern.groupindex:
                raise ValueError(f"Unknown capture group: {capture.group}")
            if not capture.path or any(not part for part in capture.path):
                raise ValueError("Invalid capture path")
            if capture.conversion not in (None, "string", "int", "float"):
                raise ValueError("Unsupported field conversion")
            fields.append((self._pattern.groupindex[capture.group], capture))
        self._fields = tuple(fields)

    def _dispatch(self, block):
        return self._active.get()(block)

    def visit(self, text: str, offset: int, budget: SearchBudget,
              continuation: Callable[[Candidate], bool]) -> bool:
        if not 0 <= offset <= len(text):
            raise ValueError("Invalid input offset")
        if budget.depth >= budget.max_depth:
            raise NormalizationResourceError("Continuation depth limit exceeded")
        if budget.calls >= budget.max_calls:
            raise NormalizationResourceError("Matcher call limit exceeded")
        budget.calls += 1
        budget.depth += 1
        error = None

        def callback(block):
            nonlocal error
            try:
                budget.events += 1
                if budget.events > budget.max_events:
                    raise NormalizationResourceError("Candidate event limit exceeded")
                start, end = block.span()
                if start != offset or not offset <= end <= len(text):
                    raise RuntimeError("Invalid native match span")
                assignments = []
                for index, capture in self._fields:
                    raw = block[index]
                    if raw is None:
                        continue
                    try:
                        value = convert(raw, capture.conversion)
                    except ValueError:
                        return pcre2.CalloutReturn.FAIL
                    assignments.append((capture.path, value))
                accepted = continuation(Candidate(end, tuple(assignments)))
                return pcre2.CalloutReturn.PASS if accepted else pcre2.CalloutReturn.FAIL
            except BaseException as exc:
                error = exc
                return pcre2.CalloutReturn.ABORT

        token = self._active.set(callback)
        try:
            try:
                match = self._pattern.match(text, offset)
            except Exception:
                if error is not None:
                    raise error
                raise
            if error is not None:
                raise error
            return match is not None
        finally:
            self._active.reset(token)
            budget.depth -= 1
