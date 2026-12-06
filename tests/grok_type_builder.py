"""Historical base-pattern registry retained as a test-only comparison control."""
from collections.abc import Mapping
import re

import pcre2

from priority import PriorityIndex


_REFERENCE = re.compile(r"%\{([A-Za-z0-9_]+)(?::([^}]+))?\}")


class GrokTypeBuilder:
    """Build a compiled registry and a separate build-time priority registry.

    Resolution is memoized per build. Only active ancestors indicate a cycle.
    Failed builds raise an exception and do not publish partial registries.
    """

    def __init__(self, base_patterns: dict[str, str], verbose: bool = True):
        self.patterns_raw = dict(base_patterns)
        self.verbose = verbose
        self.type_registry: dict[str, pcre2.Pattern] = {}
        self.expanded_patterns: dict[str, str] = {}
        self.priority_registry: dict[str, int] = {}
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def build_registry(self, overrides: Mapping[str, int] | None = None
                       ) -> dict[str, pcre2.Pattern]:
        resolved: dict[str, str] = {}
        active: list[str] = []

        def resolve(name: str) -> str:
            if name in resolved:
                return resolved[name]
            if name in active:
                raise ValueError("Cyclic base pattern reference: " +
                                 " -> ".join([*active, name]))
            if name not in self.patterns_raw:
                raise ValueError(f"Undefined base pattern: {name}")
            active.append(name)
            try:
                def substitute(match: re.Match[str]) -> str:
                    if match[2] is not None:
                        raise ValueError(f"Field annotation in base pattern {name}")
                    return "(?:" + resolve(match[1]) + ")"

                source = _REFERENCE.sub(substitute, self.patterns_raw[name])
                resolved[name] = source
                return source
            finally:
                active.pop()

        self.errors.clear()
        compiled = {}
        try:
            for name in sorted(self.patterns_raw):
                source = resolve(name)
                try:
                    compiled[name] = pcre2.compile(source)
                except pcre2.PatternError as exc:
                    raise ValueError(f"Invalid regex in base pattern {name}: {exc}") from exc
            ranks = PriorityIndex().bulk_build(resolved, overrides,
                                               raw_patterns=self.patterns_raw)
        except ValueError as exc:
            self.errors.append(str(exc))
            raise

        self.expanded_patterns = resolved
        self.type_registry = compiled
        self.priority_registry = ranks
        return compiled
