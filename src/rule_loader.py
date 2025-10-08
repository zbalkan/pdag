"""
rule_loader.py — Builds type and rule registries from Grok-style rulebases.
Faithful to liblognorm semantics but Grok-compatible.
"""

from __future__ import annotations
from dataclasses import dataclass, field
import os

import regex
from rule_dependency_graph import RuleDependencyGraph


@dataclass
class RuleLoader:
    """
    Load and classify Grok-style rules from a directory path.
    Separates base (primitive) patterns from complex rule definitions.
    """
    pattern_dir: str
    graph: RuleDependencyGraph = field(default_factory=RuleDependencyGraph)
    base_patterns: dict[str, str] = field(default_factory=dict)
    complex_rules: dict[str, str] = field(default_factory=dict)
    aliases: dict[str, str] = field(default_factory=dict)

    GROK_PATTERN = regex.compile(r"%{([\w]+)(?::([\w\[\]\.]+))(?::([\w]+))?}")

    def __post_init__(self):
        raw_rules = self._load_from_dir(self.pattern_dir)
        self._classify_rules(raw_rules)
        self._build_dependency_graph(raw_rules)
        self._validate_graph()

    # -------------------------------------------------------------------------
    # 1. Load all .grok/.pattern/.rulebase files in directory
    # -------------------------------------------------------------------------
    def _load_from_dir(self, path: str) -> dict[str, str]:
        rules: dict[str, str] = {}
        for root, _, files in os.walk(path):
            for f in files:
                # if not f.endswith((".grok", ".pattern", ".rulebase")):
                #     continue
                file_path = os.path.join(root, f)
                with open(file_path, "r", encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip()
                        if not line or line.startswith("#"):
                            continue
                        try:
                            name, body = line.split(" ", 1)
                            rules[name.strip()] = body.strip()
                        except ValueError:
                            continue
        if not rules:
            raise FileNotFoundError(f"No Grok pattern files found under {path}")
        return rules

    # -------------------------------------------------------------------------
    # 2. Classify rules into base / alias / complex
    # -------------------------------------------------------------------------
    def _classify_rules(self, raw_rules: dict[str, str]):
        for name, body in raw_rules.items():
            body = self.__sanitize_brackets(body)
            captures = list(self.GROK_PATTERN.finditer(body))
            if not captures:
                self.base_patterns[name] = body
            else:
                referenced = [m.group(1) for m in captures]
                if len(referenced) == 1 and referenced[0] != name and not regex.search(r":", body):
                    self.aliases[name] = body
                else:
                    self.complex_rules[name] = body

    # -------------------------------------------------------------------------
    # 3. Build dependency graph
    # -------------------------------------------------------------------------
    def _build_dependency_graph(self, raw_rules: dict[str, str]):
        for name, body in raw_rules.items():
            for ref in self._extract_refs(body):
                self.graph.add_edge(name, ref)

    def _extract_refs(self, body: str) -> list[str]:
        return [m.group(1) for m in self.GROK_PATTERN.finditer(body)]

    # -------------------------------------------------------------------------
    # 4. Validate DAG (no circular dependencies)
    # -------------------------------------------------------------------------
    def _validate_graph(self):
        # cycle = self.graph.detect_cycle()
        # if cycle:
        #     raise ValueError(f"Circular dependency detected: {' -> '.join(cycle)}")
        ...

    # -------------------------------------------------------------------------
    # 5. Export base and complex pattern dictionaries
    # -------------------------------------------------------------------------
    def load(self) -> tuple[dict[str, str], dict[str, str]]:
        """Return base and complex rule mappings for downstream builders."""
        return self.base_patterns, self.complex_rules


    def __sanitize_brackets(self, pattern: str) -> str:
        def replace_nested_brackets_in_cg(m: regex.Match) -> str:
            inner = m.group(1)
            underscored = "_".join(regex.findall(r"\[(\w+)\]", inner))
            return f"<{underscored}>"

        # Step 1: Sanitize named capture groups like <[rails][controller]> → <rails_controller>
        sanitized = regex.sub(r"<((?:\[\w+\])+)>", replace_nested_brackets_in_cg, pattern)

        # Step 2: Replace bracketed IDs like [http][method] → http.method
        def id_replacer(m: regex.Match) -> str:
            raw_id = m.group(1)
            if regex.match(r"^\[.+\]$", raw_id):  # Entirely bracketed
                parts = regex.findall(r"\[([^\[\]]+)\]", raw_id)
                return f"{'.'.join(parts)}"
            return m.group(0)

        result = regex.sub(r"((?:\[\w+\])+)", id_replacer, sanitized)

        return result

