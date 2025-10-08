"""
GrokLogNorm — Unified runtime normalization engine.
Faithful to liblognorm semantics: explicit stage orchestration (no heavy constructors).

Stages:
    1. RuleLoader     → Reads all Grok patterns and rulebases
    2. GrokTypeBuilder → Registers base patterns into type registry
    3. GrokRuleBuilder → Builds tokenized RuleEntry objects from complex rules
    4. PDAG            → Adds all rules, collapses, and prepares for normalization
"""

from __future__ import annotations
import logging

from grok_rule_tokens import RuleEntry
from rule_loader import RuleLoader
from grok_type_builder import GrokTypeBuilder
from grok_rule_builder import GrokRuleBuilder
from pdag import PDAG
from transformer import ASTtoPDAGTransformer

logger = logging.getLogger(__name__)


class GrokLogNorm:
    """High-level normalization engine combining Grok syntax with liblognorm semantics."""

    def __init__(self, pattern_dir: str):
        self.pattern_dir = pattern_dir
        self._initialized = False
        self._pdag: PDAG | None = None
        self._type_registry = None
        self._rules: dict[str, RuleEntry] = {}
        self.__initialize()

    # ----------------------------------------------------------------------
    # Initialization pipeline (explicit orchestration)
    # ----------------------------------------------------------------------
    def __initialize(self) -> None:
        logger.info("Initializing GrokLogNorm normalization engine (pattern_dir=%s)...", self.pattern_dir)

        # ------------------------------------------------------------------
        # 1. Load rulebase and classify patterns
        # ------------------------------------------------------------------
        try:
            loader = RuleLoader(self.pattern_dir)
            base_patterns, complex_patterns = loader.load()
            logger.info(
                "Loaded %d base patterns and %d complex rules.",
                len(base_patterns), len(complex_patterns)
            )
        except Exception as e:
            logger.exception("Failed to load rulebase: %s", e)
            return

        # ------------------------------------------------------------------
        # 2. Build type registry (base patterns)
        # ------------------------------------------------------------------
        try:
            type_builder = GrokTypeBuilder()
            for name, pattern in base_patterns.items():
                type_builder.add_type(name, pattern)
            self._type_registry = type_builder.build_registry()
            logger.info("Type registry built with %d entries.", len(self._type_registry))
        except Exception as e:
            logger.exception("Failed to build type registry: %s", e)
            return

        # ------------------------------------------------------------------
        # 3. Build rules (complex patterns → tokenized rule entries)
        # ------------------------------------------------------------------
        try:
            builder = GrokRuleBuilder(self._type_registry)
            for name, body in complex_patterns.items():
                builder.add_rule(name, body)
            self._rules = builder.build_entries()
            logger.info("Built %d rule entries.", len(self._rules))
        except Exception as e:
            logger.exception("Failed to build rule entries: %s", e)
            return

        # ------------------------------------------------------------------
        # 4. Construct PDAG and collapse duplicates
        # ------------------------------------------------------------------
        try:
            pdag = PDAG(self._type_registry)
            transformer = ASTtoPDAGTransformer(pdag)
            for rule in self._rules.values():
                transformer.insert_rule(rule)
            pdag.collapse()
            pdag.trace_dump('./pdag.dot')
            self._pdag = pdag
            logger.info("PDAG built and collapsed (nodes=%d).", len(pdag.nodes))
        except Exception as e:
            logger.exception("Failed to build PDAG: %s", e)
            return

        self._initialized = True
        logger.info("GrokLogNorm successfully initialized.")

    # ----------------------------------------------------------------------
    # Public API
    # ----------------------------------------------------------------------
    def normalize(self, text: str) -> dict | None:
        """
        Normalize a single log line using the compiled PDAG.

        Returns:
            dict[str, str] of parsed fields if successful,
            None if no rule matched.
        """
        if not self._initialized or not self._pdag:
            logger.error("Engine not initialized.")
            return None
        return self._pdag.normalize(text)

    def is_ready(self) -> bool:
        """Return True if initialization succeeded."""
        return self._initialized
