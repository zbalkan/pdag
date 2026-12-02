"""
RuleLoader: Reads Grok pattern files, analyzes dependencies,
and classifies patterns into base and complex categories.
"""

import logging
import re
import pcre2
import networkx as nx
from pathlib import Path
from typing import Dict, Set, Tuple


# Recognize native named field captures without mistaking lookbehind,
# escaped literals, quoted literals or ordinary character classes for fields.
_NATIVE_TOKENS = re.compile(
    r"\\Q.*?(?:\\E|\Z)|\\.|"
    r"\[\^?\]?(?:\\.|\[:[^]]+:\]|[^\]\\])*\]|"
    r"\(\?#[^)]*\)|"
    r"(?P<capture>\(\?(?:P?<[^<>=!\s]+>|'[^'\s]+'))",
    re.DOTALL,
)


def _has_native_capture(body: str) -> bool:
    return any(match["capture"] is not None
               for match in _NATIVE_TOKENS.finditer(body))


class RuleLoader:
    """
    Loads Grok pattern files and splits them into:
      1. Base patterns  → atomic regexes or aliases that do not resolve to a complex pattern.
      2. Complex patterns → patterns containing field captures OR aliases to complex patterns.

    Responsibilities:
      - Load all pattern files from a directory.
      - Analyze dependency graph for cycles (optional but good practice).
      - Classify each pattern with correct alias resolution.
      - Return base_patterns and complex_patterns as dictionaries.
    """

    def __init__(self, pattern_dir: str, verbose: bool = True):
        self.pattern_dir = Path(pattern_dir)
        self.verbose = verbose
        self.patterns_raw: Dict[str, str] = {}
        self.dependency_graph = nx.DiGraph()
        self.errors, self.warnings = [], []

        # --- NEW: Attributes for the corrected classification logic ---
        self._complexity_cache: Dict[str, bool] = {}
        # Regex to find field captures like %{TYPE:field}
        self.field_capture_re = pcre2.compile(r"%\{[A-Za-z0-9_]+:.+\}")
        # Regex to find all dependencies, e.g., %{TYPE} or %{TYPE:field}
        self.dependency_re = pcre2.compile(r"%\{([A-Za-z0-9_]+)(?::[^}]+)?\}")
        # ---

    def load(self) -> Tuple[Dict[str, str], Dict[str, str]]:
        """Entry point: load and classify patterns."""
        self.__load_files()
        if self.errors:
            logging.error("Aborting due to earlier file errors.")
            return {}, {}

        self.__build_dependency_graph()
        # Abort if cycles are found, as they can break parsers.
        if self.errors:
            logging.error("Aborting due to cyclic dependencies.")
            return {}, {}
            
        base, complex_ = self.__classify_patterns()
        return base, complex_

    # ----------------------------------------------------------------------
    # File Loading and Graph Building (Unchanged)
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
            except Exception as e:
                msg = f"Error reading {file}: {e}"
                self.errors.append(msg)
                logging.error(msg)

    def __build_dependency_graph(self) -> None:
        """Detect pattern dependencies and check for cycles."""
        for name, body in self.patterns_raw.items():
            # Ensure the source pattern itself is a node
            if name not in self.dependency_graph:
                self.dependency_graph.add_node(name)

            # Find all dependencies. The findall method returns a list of strings
            # when the input (body) is a string.
            dependencies = self.dependency_re.findall(body)

            for dep_name in dependencies:
                # Ensure the target dependency exists as a node before adding an edge
                if dep_name not in self.dependency_graph:
                    self.dependency_graph.add_node(dep_name)
                
                # Add a directed edge from the current pattern to its dependency
                self.dependency_graph.add_edge(name, dep_name)

        # --- Cycle Detection Logic (remains the same) ---
        try:
            # Find all simple cycles in the directed graph
            cycles = list(nx.simple_cycles(self.dependency_graph))
            if cycles:
                for cycle in cycles:
                    # Make the cycle path clear, e.g., A -> B -> A
                    msg = f"Cyclic dependency detected: {' -> '.join(cycle + [cycle[0]])}"
                    logging.error(msg)
                    self.errors.append(msg)
        except Exception as e:
            # Catch potential errors during cycle detection, though less common with this setup
            msg = f"An error occurred during cycle detection: {e}"
            logging.warning(msg)
            self.warnings.append(msg)

    # ----------------------------------------------------------------------
    # CORRECTED Classification Logic
    # ----------------------------------------------------------------------

    def __is_complex(self, name: str, seen: Set[str] | None = None) -> bool:
        """
        Recursively determines if a pattern is complex. A pattern is complex if it
        either contains a field capture itself or references another pattern that is complex.
        """
        if name in self._complexity_cache:
            return self._complexity_cache[name]

        if seen is None:
            seen = set()
        if name in seen:
            return False  # Cycle detected; a chain of aliases isn't complex by itself.

        body = self.patterns_raw.get(name)
        if body is None:
            self.warnings.append(f"Pattern '{name}' is referenced but not defined.")
            return False

        seen.add(name)

        # 1. Direct complexity: Does the pattern's own body contain a field capture?
        if self.field_capture_re.search(body) or _has_native_capture(body):
            self._complexity_cache[name] = True
            seen.remove(name)
            return True

        # 2. Indirect complexity: Does it depend on any pattern that is complex?
        dependencies = self.dependency_re.findall(body)
        for dep_name in dependencies:
            if self.__is_complex(dep_name, seen):
                self._complexity_cache[name] = True
                seen.remove(name)
                return True

        # 3. If no direct or indirect complexity, it's a base pattern.
        self._complexity_cache[name] = False
        seen.remove(name)
        return False

    def __classify_patterns(self) -> Tuple[Dict[str, str], Dict[str, str]]:
        """
        Classifies all patterns into base and complex, correctly handling alias resolution.
        """
        base_patterns: Dict[str, str] = {}
        complex_patterns: Dict[str, str] = {}
        self._complexity_cache.clear() # Ensure a fresh run

        for name, body in self.patterns_raw.items():
            if self.__is_complex(name):
                complex_patterns[name] = body
            else:
                base_patterns[name] = body
        
        logging.info(
            f"Classification complete: {len(base_patterns)} base patterns, "
            f"{len(complex_patterns)} complex patterns."
        )
        return base_patterns, complex_patterns

