"""Public record-only interface to the qualified motif-first normalization graph."""
from collections.abc import Iterable, Mapping
import logging

from motif_graph_builder import build_motif_graph
from motif_registry import InvalidRulebaseError
from rule_loader import RuleLoader


class GrokLogNorm:
    """Load reusable definitions and explicitly select normalization rules.

    Initialization is synchronous and atomic. Invalid configurations raise
    InvalidRulebaseError; no partially initialized engine is published.
    """

    def __init__(self, pattern_dir: str, verbose: bool = True, *,
                 entrypoints: Iterable[str], overrides: Mapping[str, int] | None = None):
        self.pattern_dir = pattern_dir
        self.verbose = verbose
        logging.info("Initializing GrokLogNorm normalization engine...")
        try:
            if isinstance(entrypoints, str):
                raise InvalidRulebaseError("Entrypoints must be an iterable of rule names, not a string")
            selected = tuple(entrypoints)
            if not selected:
                raise InvalidRulebaseError("At least one explicit normalization entrypoint is required")
            loader = RuleLoader(pattern_dir, verbose)
            base, complex_ = loader.load()
            if loader.errors:
                raise InvalidRulebaseError("; ".join(loader.errors))
            self._graph, _ = build_motif_graph(base, complex_, selected, overrides=overrides)
        except InvalidRulebaseError as exc:
            logging.error("Invalid rulebase: %s", exc)
            raise
        logging.info("GrokLogNorm successfully initialized.")

    def normalize(self, text: str) -> dict | None:
        """Return a typed record (possibly empty), or None for ordinary no-match.

        Resource exhaustion and engine failures propagate to the caller.
        Rule identity remains internal.
        """
        return self._graph.normalize(text)

    def is_ready(self) -> bool:
        """Retain the readiness API; successful construction implies readiness."""
        return True
