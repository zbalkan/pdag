"""Invocation-local search limits shared by graph and native matchers."""
from dataclasses import dataclass


class NormalizationResourceError(RuntimeError):
    """A normalization resource budget was exceeded, not a rejected candidate."""


@dataclass(slots=True)
class SearchBudget:
    max_events: int = 100_000
    max_depth: int = 32
    max_calls: int = 100_000
    events: int = 0
    depth: int = 0
    calls: int = 0

    def consume_call(self) -> None:
        if self.calls >= self.max_calls:
            raise NormalizationResourceError("Matcher call limit exceeded")
        self.calls += 1

    def consume_event(self) -> None:
        self.events += 1
        if self.events > self.max_events:
            raise NormalizationResourceError("Candidate event limit exceeded")
