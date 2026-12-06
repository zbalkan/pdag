"""B: whole rules and conservative literal-prefix dictionary dispatch.

Alternative semantic policy: canonical rule-name order rather than the
existing candidate-first graph order. All matching/extraction stays within
one native invocation per attempted rule. No registry ranks or graph are
needed by the candidate itself. The harness independently builds the graph
for comparison, not as part of this backend.
"""
from collections import defaultdict
from contextvars import ContextVar
from types import MappingProxyType

import pcre2

from continuation_matcher import _NATIVE_LIMITS, _NATIVE_RESOURCE_ERRORS
from grok_rule_compiler import GrokRuleCompiler
from motif_graph_builder import decompose
from normalization_graph import materialize
from regex_transition import convert
from search_budget import NormalizationResourceError

POLICY = "canonical"


class Rule:
    def __init__(self, compiled, flags, jit):
        self.name = compiled.name
        self.active = ContextVar("whole_rule")
        self.pattern = pcre2.compile(_NATIVE_LIMITS + r"\A(?:" + compiled.source + r")\z(?C1)",
                                     flags=flags, jit=jit, callout=self.dispatch)
        self.fields = tuple((self.pattern.groupindex[c.group], c) for c in compiled.captures)

    def dispatch(self, block):
        return self.active.get()(block)

    def run(self, subject, budget):
        if budget.depth >= budget.max_depth:
            raise NormalizationResourceError("Continuation depth limit exceeded")
        budget.consume_call()
        budget.depth += 1
        budget.peak_depth = max(budget.depth, budget.peak_depth)
        result = error = None

        def callback(block):
            nonlocal result, error
            try:
                budget.consume_event()
                assignments = []
                for index, field in self.fields:
                    raw = block[index]
                    if raw is not None:
                        try:
                            value = convert(raw, field.conversion)
                        except ValueError:
                            return pcre2.CalloutReturn.FAIL
                        assignments.append((field.path, value))
                record = materialize(tuple(assignments))
                if record is None:
                    return pcre2.CalloutReturn.FAIL
                result = self.name, record
                return pcre2.CalloutReturn.PASS
            except BaseException as exc:
                error = exc
                return pcre2.CalloutReturn.ABORT

        token = self.active.set(callback)
        try:
            try:
                # Pattern.match() passes match-time PCRE2_ANCHORED, which
                # excludes JIT. An explicit compile-time start assertion
                # permits search() without changing whole-subject semantics.
                match = self.pattern.search(subject)
            except Exception as exc:
                if error is not None:
                    raise error
                if isinstance(exc, pcre2.LibraryError):
                    if exc.code in _NATIVE_RESOURCE_ERRORS:
                        raise NormalizationResourceError(
                            f"Native PCRE2 {_NATIVE_RESOURCE_ERRORS[exc.code]} limit exceeded") from exc
                    if exc.code == -46:
                        raise NormalizationResourceError("Native PCRE2 JIT stack limit exceeded") from exc
                raise
            if error is not None:
                raise error
            if (match is None) != (result is None):
                raise RuntimeError("Inconsistent whole-rule acceptance")
            return result
        finally:
            self.active.reset(token)
            budget.depth -= 1


def literal_prefix(raw, expanded):
    # Reuse the qualified conservative decomposition's literal-prefix
    # analysis only. It guards top-level alternation, quantifiers, ignored
    # syntax, option settings and match-start assertions. Never filter on
    # an unproved field value or assume a literal is a complete discriminator.
    prefix = []
    for part in decompose(raw, expanded):
        if part.kind != "literal":
            break
        prefix.append(part.source)
    return "".join(prefix)


class WholeRuleDispatch:
    def __init__(self, compiled, prefixes, flags, jit, priorities=None):
        self.priorities = MappingProxyType(dict(priorities or {}))
        self.rules = MappingProxyType({c.name: Rule(c, flags, jit) for c in compiled})
        buckets = defaultdict(list)
        for name, prefix in prefixes.items():
            buckets[(len(prefix), prefix)].append(name)
        self.buckets = MappingProxyType({k: tuple(sorted(v)) for k, v in buckets.items()})
        self.lengths = tuple(sorted({length for length, _ in buckets}))
        self.metadata = {"rules": len(compiled), "prefix_buckets": len(buckets),
                         "prefix_lengths": self.lengths,
                         "unfiltered_rules": len(buckets.get((0, ""), ())),
                         "jit_requested": jit, "flags": int(flags),
                         "anchoring": "explicit_start_end_assertions_search"}

    def run(self, subject, budget):
        # Include every compatible bucket, including the empty prefix;
        # globally sort the selected candidates to preserve the new policy.
        candidates = sorted((name for length in self.lengths if length <= len(subject)
                             for name in self.buckets.get((length, subject[:length]), ())),
                            key=lambda name: (-self.priorities.get(name, 0), name))
        for name in candidates:
            result = self.rules[name].run(subject, budget)
            if result is not None:
                return result
        return None


def build_modes(base, complex_, names, graph):
    if not names or len(set(names)) != len(names):
        raise ValueError("Explicit unique entrypoints required")
    compiler = GrokRuleCompiler(base, complex_)
    compiled = [compiler.compile_rule(name, jit=False) for name in sorted(names)]
    definitions = base | complex_
    prefixes = {c.name: literal_prefix(definitions[c.name], c.source) for c in compiled}
    modes, metadata = {}, {}
    for label, flags, jit in (
        ("dispatch_noopt", pcre2.NOOPT, False),
        ("dispatch_default", 0, False),
        ("dispatch_jit", 0, True),
    ):
        try:
            engine = WholeRuleDispatch(compiled, prefixes, flags, jit)
        except pcre2.LibraryError as exc:
            if not jit:
                raise
            metadata[label] = {"compile_error": str(exc), "code": exc.code}
            continue
        modes[label] = engine.run
        metadata[label] = engine.metadata
    return modes, metadata
