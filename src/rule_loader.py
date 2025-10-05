"""
RuleLoader: Reads Grok pattern files, analyzes dependencies,
and classifies patterns into base and complex categories.
"""

import logging
import pcre2
import networkx as nx
from pathlib import Path


class RuleLoader:
    """
    Loads Grok pattern files and splits them into:
      1. Base patterns  → atomic regexes or aliases to bases
      2. Complex patterns → composed of multiple subtypes or fields

    Responsibilities:
      - Load all pattern files from a directory
      - Analyze dependency graph using networkx
      - Classify each pattern
      - Return base_patterns and complex_patterns as dictionaries
    """

    def __init__(self, pattern_dir: str, verbose: bool = True):
        self.pattern_dir = Path(pattern_dir)
        self.verbose = verbose
        self.patterns_raw: dict[str, str] = {}
        self.dependency_graph = nx.DiGraph()
        self.errors, self.warnings = [], []

    def load(self) -> tuple[dict[str, str], dict[str, str]]:
        """Entry point: load and classify patterns."""
        self.__load_files()
        if self.errors:
            logging.error("Aborting due to earlier file errors.")
            return {}, {}

        self.__build_dependency_graph()
        base, complex_ = self.__classify_patterns()
        return base, complex_

    # ----------------------------------------------------------------------
    # Internal helpers
    # ----------------------------------------------------------------------

    def __load_files(self) -> None:
        """Load all *.patterns files from the directory."""
        logging.debug(f"Scanning directory: {self.pattern_dir}")
        if not self.pattern_dir.exists():
            msg = f"Pattern directory not found: {self.pattern_dir}"
            logging.error(msg)
            self.errors.append(msg)
            return

        for file in self.pattern_dir.glob("**/*"):
            if file.is_dir():
                continue
            try:
                with open(file, encoding="utf-8") as f:
                    for lineno, line in enumerate(f, 1):
                        line = line.strip()
                        if not line or line.startswith("#"):
                            continue
                        parts = line.split(None, 1)
                        if len(parts) != 2:
                            self.warnings.append(f"Malformed line {lineno} in {file.name}: {line}")
                            continue
                        name, body = parts
                        if name in self.patterns_raw:
                            self.warnings.append(f"Duplicate pattern {name} in {file.name}")
                        self.patterns_raw[name] = body
                        logging.debug(f"Loaded pattern {name} = {body}")
            except Exception as e:
                msg = f"Error reading {file}: {e}"
                self.errors.append(msg)
                logging.error(msg)

    def __build_dependency_graph(self) -> None:
        """Detect pattern dependencies (e.g., %{USER} in %{GREEDYDATA:msg})."""
        ref_re = pcre2.compile(r"%\{([A-Za-z0-9_]+)")
        for name, body in self.patterns_raw.items():
            self.dependency_graph.add_node(name)
            deps = ref_re.findall(body)
            for dep in deps:
                self.dependency_graph.add_edge(name, dep)
            if deps:
                logging.debug(f"{name} depends on {deps}")

        # Detect cycles
        for cycle in nx.simple_cycles(self.dependency_graph):
            msg = f"Cyclic dependency detected: {' -> '.join(cycle)}"
            logging.error(msg)
            self.errors.append(msg)

    def __classify_patterns(self) -> tuple[dict[str, str], dict[str, str]]:
        """
        Classify raw Grok patterns into:
        - base_patterns: atomic or alias patterns with no field assignments
        - complex_patterns: patterns that define fields (rules)

        A pattern is considered complex if it contains at least one
        %{TYPE:FIELD} or %{TYPE:[nested][field]} reference.
        """

        base_patterns: dict[str, str] = {}
        complex_patterns: dict[str, str] = {}

        # Regex to detect Grok references with fields (composite)
        field_re = pcre2.compile(r"%\{[A-Za-z0-9_]+:[^}]+\}")

        for name, body in self.patterns_raw.items():
            body_stripped = body.strip()

            # Case 1: Has at least one field reference → complex
            if field_re.search(body):
                complex_patterns[name] = body
                continue

            # Case 2: Alias pattern (pure reference)
            alias_match = pcre2.fullmatch(r"%\{([A-Za-z0-9_]+)\}", body_stripped)
            if alias_match:
                base_patterns[name] = body
                continue

            # Case 3: No fields or aliases → base
            base_patterns[name] = body

        logging.info(
            f"Classified {len(base_patterns)} base patterns "
            f"and {len(complex_patterns)} complex patterns."
        )

        return base_patterns, complex_patterns

