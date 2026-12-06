"""A: compile ordered trie suffix regions; retain only necessary frontiers.

Experimental backend. The existing graph supplies the logical order, not
runtime traversal. It is not a public API, and preparation currently retains
the cost of constructing the reference graph. No failure cache. Terminal
conversion is deliberately deferred; resource envelopes are not equivalent.
"""
from contextvars import ContextVar
from dataclasses import dataclass, replace
import re
from types import MappingProxyType

import pcre2

from continuation_matcher import _NATIVE_LIMITS, _NATIVE_RESOURCE_ERRORS
from grok_rule_compiler import GrokRuleCompiler
from normalization_graph import materialize
from regex_transition import convert
from research_execution import renamed
from search_budget import NormalizationResourceError

POLICY = "local"
# Native compile-size error codes, not a catch-all for invalid syntax.
_SIZE_ERRORS = frozenset({120, 188, 197})
_MAX_PLAN_SOURCE = 1_000_000


@dataclass(frozen=True, slots=True)
class Endpoint:
    rule: str | None
    target: int | None
    fields: tuple


class Region:
    def __init__(self, source, endpoints, flags, jit, *, directives=""):
        self.active = ContextVar("native_region")
        self.pattern = pcre2.compile(_NATIVE_LIMITS + directives + r"\G(?:" + source + ")",
                                     flags=flags, jit=jit,
                                     callout=self.dispatch)
        self.endpoints = tuple(
            replace(e, fields=tuple((self.pattern.groupindex[c.group], c) for c in e.fields))
            for e in endpoints
        )
        self.source_chars = len(source)

    def dispatch(self, block):
        return self.active.get()(block)

    def visit(self, subject, offset, budget, resume):
        if budget.depth >= budget.max_depth:
            raise NormalizationResourceError("Continuation depth limit exceeded")
        budget.consume_call()
        budget.depth += 1
        budget.peak_depth = max(budget.peak_depth, budget.depth)
        result = error = None

        def callback(block):
            nonlocal result, error
            try:
                budget.consume_event()
                endpoint = self.endpoints[int(block.value)]
                start, end = block.span()
                if start != offset or not offset <= end <= len(subject):
                    raise RuntimeError("Invalid native region span")
                raw = tuple((capture, value) for index, capture in endpoint.fields
                            if (value := block[index]) is not None)
                result = resume(endpoint, end, raw)
                return pcre2.CalloutReturn.PASS if result is not None else pcre2.CalloutReturn.FAIL
            except BaseException as exc:
                error = exc
                return pcre2.CalloutReturn.ABORT

        token = self.active.set(callback)
        try:
            try:
                match = self.pattern.search(subject, offset)
            except Exception as exc:
                if error is not None:
                    raise error
                if isinstance(exc, pcre2.LibraryError) and exc.code in _NATIVE_RESOURCE_ERRORS:
                    raise NormalizationResourceError(
                        f"Native PCRE2 {_NATIVE_RESOURCE_ERRORS[exc.code]} limit exceeded") from exc
                if isinstance(exc, pcre2.LibraryError) and exc.code == -46:
                    raise NormalizationResourceError("Native PCRE2 JIT stack limit exceeded") from exc
                raise
            if error is not None:
                raise error
            if (match is None) != (result is None):
                raise RuntimeError("Inconsistent region acceptance")
            return result
        finally:
            self.active.reset(token)
            budget.depth -= 1


class NativeRegions:
    def __init__(self, base, complex_, graph, flags=pcre2.NOOPT, jit=False):
        self.graph = graph
        fragments = {}
        name = "EXPERIMENT_FRAGMENT"
        while name in base or name in complex_:
            name += "_"
        plans = {}
        split_nodes = set()
        fused_frontiers = set()
        attempts = 0
        size_failures = []
        compile_source_chars = 0

        def fragment(edge):
            kind, raw, *tail = edge.order_key
            if kind == "literal":
                return re.escape(raw), ()
            key = edge.order_key
            if key not in fragments:
                rule = GrokRuleCompiler(base, complex_ | {name: raw}).compile_rule(name, jit=False)
                source = "(?:" + rule.source + ")"
                if kind == "composite" and not tail:
                    source += r"\z"
                fragments[key] = source, rule.captures
            return fragments[key]

        def make(node, *, frontier=False, fuse=False, only=None, terminal_only=False):
            nonlocal attempts, compile_source_chars
            endpoints = []
            serial = 0

            def tag(rule, target, fields):
                i = len(endpoints)
                endpoints.append(Endpoint(rule, target, fields))
                return "(?C'" + str(i) + "')"

            def edge_source(edge, fields):
                nonlocal serial
                source, captures = fragment(edge)
                mapping = {}
                renamed_fields = []
                for c in captures:
                    new = f"f{serial}"
                    serial += 1
                    mapping[c.group] = new
                    renamed_fields.append(replace(c, group=new))
                # A noncapturing group retains the fragment's lexical scope.
                return renamed(source, mapping), fields + tuple(renamed_fields)

            def emit(current, fields=(), root=True):
                n = graph.nodes[current]
                options = []
                edges = n.edges
                if root and (only is not None or terminal_only):
                    edges = () if terminal_only else (only,)
                for edge in edges:
                    source, captured = edge_source(edge, fields)
                    if frontier and (not fuse or edge.target not in split_nodes):
                        options.append(source + tag(None, edge.target, captured))
                    else:
                        options.append(source + emit(edge.target, captured, False))
                if n.accepting and (not root or only is None):
                    options.append(r"\z" + tag(n.accepting[0], None, fields))
                if not options:
                    return "(?!)"
                return "(?:" + "|".join(options) + ")" if len(options) > 1 else options[0]

            source = emit(node)
            attempts += 1
            compile_source_chars += len(source)
            if attempts > 4 * len(graph.nodes) + 1 or compile_source_chars > _MAX_PLAN_SOURCE:
                raise ValueError("Experimental region preparation bound exceeded")
            return Region(source, endpoints, flags, jit)

        def prepare(node):
            if node in plans:
                return
            try:
                plans[node] = (make(node),)
                return
            except pcre2.PatternError as exc:
                if exc.code not in _SIZE_ERRORS:
                    raise
                size_failures.append((node, exc.code, "suffix"))
            # Determine the compilable suffix frontier first. Fuse contiguous
            # failed ancestors into one prefix expression, retaining candidate
            # order and all internal terminal alternatives. The boundary
            # callback now reaches a compiled suffix, not every failed node.
            split_nodes.add(node)
            for edge in graph.nodes[node].edges:
                prepare(edge.target)
            if any(edge.target in split_nodes for edge in graph.nodes[node].edges):
                try:
                    plans[node] = (make(node, frontier=True, fuse=True),)
                    fused_frontiers.add(node)
                    return
                except pcre2.PatternError as exc:
                    if exc.code not in _SIZE_ERRORS:
                        raise
                    size_failures.append((node, exc.code, "fused_frontier"))
            # A large fused prefix may still exceed the native size limit.
            # Retain the ordered one-level frontier in that case.
            try:
                plans[node] = (make(node, frontier=True),)
            except pcre2.PatternError as exc:
                if exc.code not in _SIZE_ERRORS:
                    raise
                size_failures.append((node, exc.code, "frontier"))
                regions = [make(node, frontier=True, only=edge) for edge in graph.nodes[node].edges]
                if graph.nodes[node].accepting:
                    regions.append(make(node, frontier=True, terminal_only=True))
                plans[node] = tuple(regions)

        prepare(0)
        # Discard intermediate compiled plans that are unreachable after
        # prefix fusion. Keep actual retained plan inventory separate from
        # attempted compilation work.
        reachable = set()
        pending = [0]
        while pending:
            node = pending.pop()
            if node in reachable:
                continue
            reachable.add(node)
            pending.extend(e.target for region in plans[node] for e in region.endpoints
                           if e.target is not None)
        plans = {node: plans[node] for node in sorted(reachable)}
        self.plans = MappingProxyType(plans)
        self.metadata = {
            "logical_nodes": len(graph.nodes), "plan_nodes": len(plans),
            "regions": sum(map(len, plans.values())), "compile_attempts": attempts,
            "size_failures": size_failures,
            "fused_frontiers": sorted(fused_frontiers & reachable),
            "retained_source_chars": sum(r.source_chars for rs in plans.values() for r in rs),
            "terminal_endpoints": sum(e.rule is not None for rs in plans.values() for r in rs for e in r.endpoints),
            "frontier_endpoints": sum(e.target is not None for rs in plans.values() for r in rs for e in r.endpoints),
        }

    def run(self, subject, budget):
        def walk(node, offset, prefix):
            def resume(endpoint, end, raw):
                captures = prefix + raw
                if endpoint.target is not None:
                    return walk(endpoint.target, end, captures)
                if end != len(subject):
                    raise RuntimeError("Partial terminal acceptance")
                try:
                    assignments = tuple((c.path, convert(value, c.conversion)) for c, value in captures)
                except ValueError:
                    return None
                record = materialize(assignments)
                return None if record is None else (endpoint.rule, record)
            for region in self.plans[node]:
                value = region.visit(subject, offset, budget, resume)
                if value is not None:
                    return value
            return None
        return walk(0, 0, ())


def build_modes(base, complex_, names, graph):
    engine = NativeRegions(base, complex_, graph)
    return {"native_regions": engine.run}, {"native_regions": engine.metadata}
