import logging
import re
import pcre2
import networkx as nx

class GrokTypeBuilder:
    """
    Builds the type registry (base pattern → compiled regex).
    The classification of base vs complex is done upstream (RuleLoader),
    so this class assumes all given patterns are base or alias patterns.

    Deviations from liblognorm:
      - Type resolution happens dynamically at build time (not static).
      - Patterns are fully flattened via recursive substitution.
    """

    def __init__(self, base_patterns: dict[str, str], verbose: bool = True):
        self.patterns_raw = base_patterns
        self.verbose = verbose

        self.dependency_graph = nx.DiGraph()
        self.type_registry: dict[str, pcre2.Pattern] = {}
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def build_registry(self) -> dict[str, pcre2.Pattern] | None:
        """
        Entry point: resolve all base and alias patterns into compiled regexes.
        Returns a dict[name, pcre2.Pattern].
        """
        self.__analyze_dependencies()
        self.__compile_base_types()

        if self.errors:
            logging.error("Aborting registry build due to previous errors.")
            return None
        return self.type_registry

    def __analyze_dependencies(self) -> None:
        """Build dependency graph for base/alias types."""
        ref_re = pcre2.compile(r"%\{([A-Za-z0-9_]+)\}")
        for name, body in self.patterns_raw.items():
            self.dependency_graph.add_node(name)
            deps = ref_re.findall(body)
            for dep in deps:
                self.dependency_graph.add_edge(name, dep)
            logging.debug(f"{name} dependencies: {deps or 'none'}")

        # Detect undefined references
        defined = set(self.patterns_raw)
        for name, deps in self.dependency_graph.adj.items():
            for dep in deps:
                if dep not in defined:
                    msg = f"Undefined dependency: {name} → {dep}"
                    logging.warning(msg)
                    self.warnings.append(msg)

        # Detect cycles
        try:
            for cycle in nx.simple_cycles(self.dependency_graph):
                msg = f"Cyclic reference detected: {' -> '.join(cycle)}"
                logging.error(msg)
                self.errors.append(msg)
        except Exception as e:
            msg = f"Cycle detection failed: {e}"
            logging.error(msg)
            self.errors.append(msg)

    def __compile_base_types(self) -> None:
        """Resolve and compile all patterns recursively."""
        for name in self.patterns_raw:
            resolved = self.__resolve_pattern(name)
            if not resolved:
                continue

            normalized = self.__normalize_pseudo_named_groups(resolved)
            try:
                pattern = pcre2.compile(normalized)
                self.type_registry[name] = pattern
                logging.debug(f"Compiled pattern: {name}")
            except Exception as e:
                msg = f"Regex compile error in {name}: {e}"
                logging.error(msg)
                self.errors.append(msg)

        logging.info(f"Built {len(self.type_registry)} base types.")

    def __resolve_pattern(self, name: str, seen: set[str] | None = None) -> str | None:
        """Recursively resolve %{NAME} references to their final regex bodies.
        Expands aliases, prevents infinite recursion, and substitutes safely."""
        if seen is None:
            seen = set()

        if name in seen:
            return None
        seen.add(name)

        body = self.patterns_raw.get(name)
        if not body:
            msg = f"Pattern {name} not found during resolution"
            logging.warning(msg)
            self.warnings.append(msg)
            return None

        # Match %{NAME} and %{NAME:field} references
        refs = pcre2.findall(r"%\{([A-Za-z0-9_]+)(?::[^\}]*)?\}", body)
        if not refs:
            return body  # already atomic regex

        for ref in refs:
            sub = self.__resolve_pattern(ref, seen)
            if not sub:
                msg = f"Unresolved reference {ref} in {name}"
                logging.warning(msg)
                self.warnings.append(msg)
                continue

            # Safe substitution: use compiled pattern and lambda
            # using re.escape for literal substitution safety
            escape = re.escape(ref)
            pattern_ref = pcre2.compile(rf"%\{{{escape}(?::[^\}}]*)?\}}")
            body = pattern_ref.sub(lambda m: f"(?:{sub})", body)

        return body


    def __normalize_pseudo_named_groups(self, pattern: str) -> str:
        """Convert (?<[rails][controller]>) → (?P<rails_controller>)"""
        group_re = pcre2.compile(r"\(\?<(\[[^\]]+\](?:\[[^\]]+\])*)>(.*?)\)")
        def repl(m):
            raw, inner = m.groups()
            norm = raw.strip('[]').replace('][', '_').replace('[', '').replace(']', '')
            return f"(?P<{norm}>{inner})"
        return group_re.sub(repl, pattern)
