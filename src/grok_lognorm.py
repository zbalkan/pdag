"""
GrokLogNorm: Unified runtime normalization engine.

This class abstracts away the full Grok → PDAG build process.
It exposes only high-level methods: initialization and normalization.
"""

import logging
from rule_loader import RuleLoader
from grok_type_builder import GrokTypeBuilder
from pdag import PDAG


class GrokLogNorm:
    """
    A high-level log normalization engine.

    Internally:
      - Loads all Grok pattern files
      - Builds a dynamic type registry
      - Constructs a PDAG using those types and complex rules

    Publicly:
      - Provides `normalize(text)` as the only external API
    """

    def __init__(self, pattern_dir: str, verbose: bool = True):
        self.pattern_dir = pattern_dir
        self.verbose = verbose
        self._initialized = False
        self._pdag: PDAG | None = None

        self.__initialize()

    def __initialize(self) -> None:
        """Private initialization pipeline."""
        logging.info("Initializing GrokLogNorm normalization engine...")

        loader = RuleLoader(self.pattern_dir, self.verbose)
        base_patterns, complex_patterns = loader.load()
        if loader.errors:
            for error in loader.errors:
                logging.error("Invalid rulebase: %s", error)
            return
        if not base_patterns:
            logging.error("No base patterns found; aborting initialization.")
            return

        builder = GrokTypeBuilder(base_patterns)
        type_registry = builder.build_registry()
        if not type_registry:
            logging.error("Type registry could not be built; aborting initialization.")
            return

        self._pdag = PDAG(type_registry, complex_patterns)
        self._initialized = True
        logging.info("GrokLogNorm successfully initialized.")

    # ----------------------------------------------------------------------
    # Public API
    # ----------------------------------------------------------------------

    def normalize(self, text: str) -> dict | None:
        """
        Normalize a single log line using the internal PDAG.

        Returns:
          dict[str, str] of parsed fields if successful,
          None if no pattern matched.
        """
        if not self._initialized or not self._pdag:
            logging.error("Engine not initialized.")
            return None

        return self._pdag.normalize(text)

    def is_ready(self) -> bool:
        """Return True if initialization succeeded."""
        return self._initialized
