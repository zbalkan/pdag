"""Build-time registry for reusable Grok definitions and generated composites.

The legacy GrokTypeBuilder remains isolated until public runtime replacement.
No matcher instrumentation or graph traversal belongs in this registry.
"""
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Literal

from grok_rule_compiler import CompiledRule, GrokRuleCompiler, semantic_source
from priority import PriorityIndex
from rule_loader import RuleLoader


class InvalidRulebaseError(ValueError):
    """Definition loading, compilation or precedence validation failed."""


@dataclass(frozen=True, slots=True)
class Motif:
    role: Literal["base", "complex", "composite"]
    raw_source: str
    compiled: CompiledRule
    semantic_source: str
    rank: int


@dataclass(frozen=True, slots=True)
class MotifRegistry:
    entries: Mapping[str, Motif]
    entrypoints: tuple[str, ...]


def build_registry(
    base: Mapping[str, str],
    complex_: Mapping[str, str],
    entrypoints: Iterable[str],
    *,
    generated: Mapping[str, str] | None = None,
    overrides: Mapping[str, int] | None = None,
) -> MotifRegistry:
    """Compile and rank the complete supplied inventory before publishing it.

    Generated composite sources use the same Grok grammar and occupy distinct
    names. Original definitions resolve only within the original namespace.
    They are never implicit entrypoints. Inline regex options are
    retained; the binding's default flags and interpreted mode are used.
    """
    base, complex_, generated = dict(base), dict(complex_), dict(generated or {})
    if base.keys() & complex_.keys() or (base.keys() | complex_.keys()) & generated.keys():
        raise InvalidRulebaseError("Duplicate motif name across compilation roles")
    selected = tuple(entrypoints)
    if len(set(selected)) != len(selected):
        raise InvalidRulebaseError("Duplicate normalization entrypoint")
    if set(selected) - (base.keys() | complex_.keys()):
        raise InvalidRulebaseError("Unknown or generated normalization entrypoint")

    definitions = base | complex_ | generated
    original_compiler = GrokRuleCompiler(base, complex_)
    generated_compiler = GrokRuleCompiler(base, complex_ | generated)
    compiled = {}
    sources = {}
    try:
        for name in sorted(definitions):
            # Generated definitions must not repair invalid original references.
            compiler = generated_compiler if name in generated else original_compiler
            rule = compiler.compile_rule(name, jit=False)
            if name in base and rule.captures or name in complex_ and not rule.captures:
                raise ValueError(f"Incorrect capture classification for {name}")
            compiled[name] = rule
            sources[name] = semantic_source(rule.source)
        ranks = PriorityIndex().bulk_build(sources, overrides, raw_patterns=definitions)
    except ValueError as exc:
        raise InvalidRulebaseError(str(exc)) from exc

    entries = {
        name: Motif("base" if name in base else "complex" if name in complex_ else "composite",
                    definitions[name], compiled[name], sources[name], ranks[name])
        for name in compiled
    }
    return MotifRegistry(MappingProxyType(entries), tuple(sorted(selected)))


def load_registry(
    pattern_dir: str,
    entrypoints: Iterable[str],
    *,
    generated: Mapping[str, str] | None = None,
    overrides: Mapping[str, int] | None = None,
) -> MotifRegistry:
    """Load definitions and expose one explicit invalid-rulebase error contract."""
    loader = RuleLoader(pattern_dir, False)
    base, complex_ = loader.load()
    if loader.errors:
        raise InvalidRulebaseError("; ".join(loader.errors))
    return build_registry(base, complex_, entrypoints, generated=generated, overrides=overrides)
