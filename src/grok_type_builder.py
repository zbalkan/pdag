import regex
from priority import RegexSpecificity
from grok_type import GrokType


class GrokTypeBuilder:
    """Constructs GrokType objects and computes regex-specific priorities."""

    def __init__(self):
        self.registry: dict[str, GrokType] = {}
        self.spec_calc = RegexSpecificity()
        self._priority_cache: dict[str, int] = {}

    # ----------------------------------------------------------------------
    # Public API
    # ----------------------------------------------------------------------
    def add_type(self, name: str, pattern: str):
        """Register a Grok base type with compiled regex and computed priority."""
        pattern = self.__sanitize_brackets(pattern)
        priority = self._get_priority(pattern)
        parser_func = self._compile_regex(pattern)
        self.registry[name] = GrokType(
            name=name,
            pattern=pattern,
            parser_func=parser_func,
            priority=priority,
        )

    def build_registry(self) -> dict[str, GrokType]:
        """Return finalized type registry for PDAG construction."""
        return self.registry

    # ----------------------------------------------------------------------
    # Internal helpers
    # ----------------------------------------------------------------------
    def _get_priority(self, pattern: str) -> int:
        if pattern not in self._priority_cache:
            self._priority_cache[pattern] = self.spec_calc.calculate_specificity(pattern)
        return self._priority_cache[pattern]

    def _compile_regex(self, pattern: str):
        cre = regex.compile(pattern)

        def parser_func(text: str, pos: int = 0):
            m = cre.match(text, pos)
            if not m:
                return None
            return (m.group(0), m.end())

        return parser_func

    def __sanitize_brackets(self, pattern: str) -> str:
        """
        Normalize nested capture names like:
          (?<[rails][controller][class]>...) → (?<rails_controller_class>...)
        Applies globally within the pattern, ensuring Python-regex validity.
        """
        import regex as re

        def replace_nested_brackets(m: re.Match) -> str:
            inner = m.group(1)
            underscored = "_".join(re.findall(r"\[(\w+)\]", inner))
            return f"<{underscored}>"

        # Replace all nested capture names anywhere in the pattern
        return re.sub(r"<((?:\[\w+\])+)>", replace_nested_brackets, pattern)

