"""Exploratory research, not a production replacement or a latency gate.

Separate causal counters from timing. All regex controls retain PCRE2's
Unicode semantics, native limits and terminal extraction validation unless
explicitly marked as a different execution/resource policy.
"""
from collections import Counter
from dataclasses import replace
import json
import re
from statistics import median
from time import perf_counter_ns
from unittest.mock import patch

import pcre2

from continuation_matcher import ContinuationMatcher, _NATIVE_LIMITS
from grok_rule_compiler import GrokRuleCompiler, _NATIVE, _escape_end, _class_end
from motif_graph_builder import build_motif_graph
from normalization_graph import Edge, GraphBuilder, literal_matcher, materialize
from qualify_performance import observe, key, sequential, compile_selected
from regex_transition import Capture, convert
from rule_loader import RuleLoader
from search_budget import NormalizationResourceError, SearchBudget
from test_canonical_grammar import DATA, record_key
from test_integrated_normalization import ENTRYPOINTS as CORPUS, cases as corpus_cases
from test_motif_graph_builder import classify
from test_production_family import family_cases
from test_zeek_family import ENTRYPOINTS as FAMILY
from test_zeek_motif_pilot import ROOT


def report(label, value):
    print("RESEARCH_" + label + " " + json.dumps(value, sort_keys=True), flush=True)


def timings(functions, count=100, rounds=5):
    """Rotated mode order, median batch mean, no instrumented timing."""
    names = tuple(functions)
    samples = {name: [] for name in names}
    for fn in functions.values():
        fn()
    for i in range(rounds):
        start_at = i % len(names)
        for name in names[start_at:] + names[:start_at]:
            start = perf_counter_ns()
            for _ in range(count):
                functions[name]()
            samples[name].append((perf_counter_ns() - start) / count / 1000)
    return {name: {"median_us": median(values), "samples_us": values}
            for name, values in samples.items()}


def graph_run(graph):
    return lambda subject, budget: graph.normalize_with_rule(subject, budget=budget)


def census(graph, cases):
    """E01: real native visits and dispatched callback events, not proxies."""
    names = {}
    for node in graph.nodes:
        for edge in node.edges:
            if isinstance(edge.matcher, ContinuationMatcher):
                names[id(edge.matcher)] = " ".join(edge.order_key)
    visits, callbacks = Counter(), Counter()
    orig_visit = ContinuationMatcher.visit

    def visit(self, *args, **kwargs):
        visits[names[id(self)]] += 1
        return orig_visit(self, *args, **kwargs)

    # _dispatch is captured at construction; existing patterns hold bound
    # methods. Patch the visit's continuation-independent callout path via
    # the instance's ContextVar callback instead, at _active.get().
    # A wrapper ContextVar records every dispatch without touching the
    # compiled pattern or changing candidate ordering.
    class Active:
        def __init__(self, original, label):
            self.original, self.label = original, label

        def set(self, callback):
            def counted(block):
                callbacks[self.label] += 1
                return callback(block)
            return self.original.set(counted)

        def get(self):
            return self.original.get()

        def reset(self, token):
            self.original.reset(token)

    matchers = {id(e.matcher): e.matcher for n in graph.nodes for e in n.edges
                if isinstance(e.matcher, ContinuationMatcher)}
    originals = {ident: matcher._active for ident, matcher in matchers.items()}
    baseline = [observe(graph_run(graph), subject)[0] for _, subject, _ in cases]
    totals = Counter()
    try:
        for ident, matcher in matchers.items():
            matcher._active = Active(originals[ident], names[ident])
        with patch.object(ContinuationMatcher, "visit", visit):
            for (_, subject, golden), expected in zip(cases, baseline, strict=True):
                outcome, work = observe(graph_run(graph), subject)
                if outcome != expected or (golden is not None and outcome != key(golden)):
                    raise AssertionError(("census changed result", subject))
                if work["resource_errors"]:
                    raise AssertionError("Census requires ordinarily completed searches")
                totals.update(work)
    finally:
        for ident, matcher in matchers.items():
            matcher._active = originals[ident]
    native = sum(visits.values())
    events = sum(callbacks.values())
    if native > totals["calls"] or events > totals["events"]:
        raise AssertionError("Native counts exceed application totals")
    return {"subjects": len(cases), "native_visits": native,
            "native_callbacks": events, "literal_attempts": totals["calls"] - native,
            "literal_candidates": totals["events"] - events,
            "resource_errors": totals["resource_errors"],
            "top_native_visits": visits.most_common(12),
            "top_callbacks": callbacks.most_common(12)}


def binding():
    """E02: hold local regex work constant; vary preceding subject length.

    UTF-enabled bytes retain UTF/UCP but the binding may revalidate the
    subject. This is a comparison of public binding paths, not a pure
    offset-conversion cost estimate. Native callout without span separates
    callback wrapping from span retrieval.
    """
    rows = []
    for alphabet in ("ascii", "unicode"):
        unit = "x" if alphabet == "ascii" else "é🙂"
        for n in (0, 256, 4096, 32768, 131072):
            prefix = unit * n
            subject = prefix + "7"
            encoded = subject.encode("utf-8")
            positions = {"str": len(prefix), "bytes": len(prefix.encode("utf-8"))}
            functions = {}
            for mode, value in (("str", subject), ("bytes", encoded)):
                def run_builder(kind, mode=mode, value=value):
                    pattern = r"7" + (r"(?C1)" if kind != "plain" else "")
                    offset = positions[mode]
                    flags = pcre2.NOOPT
                    if mode == "bytes":
                        pattern = pattern.encode("utf-8")
                        flags |= pcre2.UNICODE

                    def callback(block):
                        if kind == "span" and block.span() != (offset, offset + 1):
                            raise AssertionError(("incorrect byte/character span", mode, offset))
                        return pcre2.CalloutReturn.PASS

                    compiled = pcre2.compile(pattern, flags=flags, jit=False,
                                             callout=callback if kind != "plain" else None)

                    def run():
                        if compiled.match(value, offset) is None:
                            raise AssertionError("constant binding probe failed")
                    return run
                for kind in ("plain", "callout", "span"):
                    functions[mode + "_" + kind] = run_builder(kind)
            rows.append({"alphabet": alphabet, "prefix_units": n,
                         "subject_bytes": len(encoded), "measurements": timings(functions, count=80)})
    return rows


def delimiter():
    """E03: same extraction and winner; compare split, fused and whole.

    The fusion is deliberately constructed only for a single unbranched
    grammar. Do not generalize it into a production graph transformation.
    """
    base = {"FIELD": "[a]+"}
    rules = {"R": r"%{FIELD:x}\tEND"}
    graph, registry = build_motif_graph(base, rules, rules)
    compiled = registry.entries["R"].compiled
    whole, _ = sequential([compiled])
    fused_builder = GraphBuilder()
    node = fused_builder.add_node()
    fused_builder.add_edge(0, Edge(node, 1, ("fused",),
        ContinuationMatcher(r"(?<x>[a]+)\t", (Capture("x", ("x",)),))))
    for char in "END":
        target = fused_builder.add_node()
        fused_builder.add_edge(node, Edge(target, 1, ("literal", char), literal_matcher(char)))
        node = target
    fused_builder.mark_accepting(node, "R")
    runs = {"split": graph_run(replace(graph, failure_reusable=frozenset())),
            "fused": graph_run(fused_builder.freeze()), "whole": whole}
    rows = []
    for n in (8, 80, 800):
        for suffix in ("END", "BAD"):
            subject = "a" * n + "\t" + suffix
            expected = ("R", {"x": "a" * n}) if suffix == "END" else None
            work = {}
            for mode, run in runs.items():
                actual, counts = observe(run, subject)
                if actual != key(expected):
                    raise AssertionError(("delimiter", n, suffix, mode, actual))
                work[mode] = counts
            rows.append({"length": n, "suffix": suffix, "work": work,
                         "timings": timings({m: lambda run=run: run(subject, SearchBudget())
                                             for m, run in runs.items()}, count=20)})
    return rows


def compact_literals(graph):
    """E04: research-only physical compaction of unbranched literal chains.

    Deliberately use physical-edge budgets and no failure cache in BOTH
    controls. Logical resource-limit equivalence is NOT asserted. The
    transformation preserves first-success order and terminal boundaries.
    """
    builder = GraphBuilder()

    def walk(old, new):
        node = graph.nodes[old]
        for rule in node.accepting:
            builder.mark_accepting(new, rule)
        for edge in node.edges:
            target = edge.target
            matcher = edge.matcher
            if edge.order_key[0] == "literal":
                literal = edge.order_key[1]
                while not graph.nodes[target].accepting and len(graph.nodes[target].edges) == 1:
                    child = graph.nodes[target].edges[0]
                    if child.order_key[0] != "literal":
                        break
                    literal += child.order_key[1]
                    target = child.target
                matcher = literal_matcher(literal)
            new_target = builder.add_node()
            builder.add_edge(new, replace(edge, target=new_target, matcher=matcher))
            walk(target, new_target)

    walk(0, 0)
    return builder.freeze()


def compare_compaction(graph, cases):
    ordinary = replace(graph, failure_reusable=frozenset())
    compact = compact_literals(graph)
    rows = []
    for name, subject, _ in cases:
        expected, before = observe(graph_run(ordinary), subject)
        actual, after = observe(graph_run(compact), subject)
        if expected != actual:
            raise AssertionError(("literal compaction outcome", name, expected, actual))
        rows.append((subject, before, after))
    work = {mode: {field: sum(row[i][field] for row in rows)
                   for field in ("calls", "events", "resource_errors")}
            for mode, i in (("ordinary", 1), ("compact", 2))}
    subjects = [row[0] for row in rows]
    return {"nodes": [len(ordinary.nodes), len(compact.nodes)], "work": work,
            "timings": timings({
                mode: lambda variant=variant: [variant.normalize(s) for s in subjects]
                for mode, variant in (("ordinary", ordinary), ("compact", compact))
            }, count=5)}


def renamed(source, mapping):
    """Rename compiler-generated captures lexically, not by text replace."""
    parts = []
    i = 0
    while i < len(source):
        if source[i] == "\\":
            end = _escape_end(source, i)
        elif source[i] == "[":
            end = _class_end(source, i)
        elif source.startswith("(?#", i):
            end = source.index(")", i + 3) + 1
        elif (capture := _NATIVE.match(source, i)) is not None:
            parts.append("(?<" + mapping[capture[1] or capture[2]] + ">")
            i = capture.end()
            continue
        else:
            end = i + 1
        parts.append(source[i:end])
        i = end
    return "".join(parts)


def native_tree(base, complex_, graph, flags, *, start_node=0):
    """E06: compile the ordered production trie into a factored expression.

    Research prototype: expand each nonliteral edge, rename captures, keep
    terminal composite anchors, emit ordered alternatives and accepting
    markers. Terminal callout validates extraction and selects the rule.
    This changes the resource envelope and extraction timing. No assertion
    of general equivalence, support for reconvergent graphs, or native JIT.
    """
    definitions = base | complex_
    name = "RESEARCH_FRAGMENT"
    while name in definitions:
        name += "_"
    fields = []
    markers = []

    def emit(node_id):
        node = graph.nodes[node_id]
        alternatives = []
        for edge in node.edges:
            kind, raw, *tail = edge.order_key
            if kind == "literal":
                source = re.escape(raw)
            else:
                fragment = GrokRuleCompiler(base, complex_ | {name: raw}).compile_rule(name, jit=False)
                mapping = {}
                for capture in fragment.captures:
                    new = f"f{len(fields)}"
                    mapping[capture.group] = new
                    fields.append(replace(capture, group=new))
                source = "(?:" + renamed(fragment.source, mapping) + ")"
                if kind == "composite" and not tail:
                    source += r"\z"
            alternatives.append(source + emit(edge.target))
        if node.accepting:
            marker = f"r{len(markers)}"
            markers.append((marker, node.accepting[0]))
            alternatives.append(r"\z(?<" + marker + ">)")
        if not alternatives:
            return "(?!)"
        return "(?:" + "|".join(alternatives) + ")" if len(alternatives) > 1 else alternatives[0]

    source = _NATIVE_LIMITS + "(?:" + emit(start_node) + r")(?C1)"
    size = {"source_chars": len(source), "capture_fields": len(fields), "markers": len(markers)}
    # One invocation at a time: explicitly an experimental single-threaded
    # control, not a concurrent public API.
    result = error = None
    events = 0

    def callback(block):
        nonlocal result, error, events
        events += 1
        try:
            assignments = []
            for field in fields:
                raw = block[field.group]
                if raw is not None:
                    try:
                        value = convert(raw, field.conversion)
                    except ValueError:
                        return pcre2.CalloutReturn.FAIL
                    assignments.append((field.path, value))
            record = materialize(tuple(assignments))
            if record is None:
                return pcre2.CalloutReturn.FAIL
            accepted = [rule for marker, rule in markers if block[marker] is not None]
            if len(accepted) != 1:
                raise AssertionError(("accepting marker", accepted))
            result = (accepted[0], record)
            return pcre2.CalloutReturn.PASS
        except BaseException as exc:
            error = exc
            return pcre2.CalloutReturn.ABORT

    try:
        pattern = pcre2.compile(source, flags=flags, jit=False, callout=callback)
    except pcre2.PatternError as exc:
        exc.research_size = size
        raise

    def run(subject, *, serialize=True):
        nonlocal result, error, events
        result = error = None
        events = 0
        try:
            matched = pattern.match(subject)
        except pcre2.LibraryError as exc:
            if error is not None:
                if isinstance(error, NormalizationResourceError):
                    return (str(error), record_key(None) if serialize else None), events
                raise error
            if exc.code in (-47, -53, -63):
                return ("native resource error " + str(exc.code), record_key(None) if serialize else None), events
            raise
        if isinstance(error, NormalizationResourceError):
            return (str(error), record_key(None) if serialize else None), events
        if error is not None:
            raise error
        if (matched is None) != (result is None):
            raise AssertionError("inconsistent native acceptance")
        return (key(result) if serialize else (None, result)), events
    return run, size


def compare_native(base, complex_, graph, cases, label, check_golden=False):
    expected = []
    for name, subject, golden in cases:
        outcome, work = observe(graph_run(graph), subject)
        if (check_golden or golden is not None) and outcome != key(golden):
            raise AssertionError(("production golden", label, name, outcome))
        expected.append((name, subject, outcome))
    rows = {}
    for mode, flags in (("noopt", pcre2.NOOPT), ("default", 0)):
        try:
            run, size = native_tree(base, complex_, graph, flags)
        except pcre2.PatternError as exc:
            rows[mode] = {**exc.research_size, "compile_error": str(exc)}
            continue
        differences = []
        total_events = 0
        for name, subject, target in expected:
            actual, events = run(subject)
            total_events += events
            if actual != target:
                differences.append({"case": name, "expected": target, "actual": actual})
        row = {**size, "cases": len(cases), "differences": differences,
               "terminal_callbacks": total_events}
        if not differences and all(target[0] is None for _, _, target in expected):
            row["timings"] = timings({
                "graph": lambda: [graph.normalize_with_rule(s) for _, s, _ in expected],
                "native_tree": lambda: [run(s, serialize=False) for _, s, _ in expected],
            }, count=5)
        rows[mode] = row
    return rows


def stress():
    """E07: compare distinct resource outcomes rather than speed ratios."""
    base = {"DATA": ".*?"}
    rules = {"R": ";".join(f"%{{DATA:f{i}}}" for i in range(4)) + ";END"}
    graph, registry = build_motif_graph(base, rules, rules)
    whole, _ = sequential([registry.entries["R"].compiled])
    optimized, _ = native_tree(base, rules, graph, 0)
    rows = []
    for count in (4, 8, 16, 40, 80):
        subject = ";".join(["x"] * count)
        row = {"fields": count}
        for mode, run in (("production", graph_run(graph)),
                          ("uncached", graph_run(replace(graph, failure_reusable=frozenset()))),
                          ("whole_noopt", whole)):
            actual, counts = observe(run, subject)
            if actual[1] != record_key(None):
                raise AssertionError(("unexpected stress match", count, mode))
            row[mode] = {"error": actual[0], **counts}
        actual, events = optimized(subject)
        if actual[1] != record_key(None):
            raise AssertionError("unexpected native stress match")
        row["native_tree_default"] = {"error": actual[0], "terminal_callbacks": events}
        rows.append(row)
    return rows


def granularity():
    """E05: hold grammar, fields and delimiter constraints fixed.

    Only region width changes; every regex region ends after a tab. No
    cache, branching or precedence changes. The final literal is the same
    in every graph; the whole-expression control includes it natively.
    """
    base = {"FIELD": "[a]+"}
    rules = {"R": "".join(r"%{FIELD:f" + str(i) + r"}\t" for i in range(8)) + "END"}
    whole, _ = sequential(compile_selected(base, rules, rules))
    runs = {"whole": whole}
    for width in (1, 2, 4, 8):
        builder = GraphBuilder()
        node = 0
        for start in range(0, 8, width):
            captures = tuple(Capture(f"g{i}", (f"f{i}",)) for i in range(start, start + width))
            source = "".join(f"(?<{c.group}>[a]+)" + r"\t" for c in captures)
            target = builder.add_node()
            builder.add_edge(node, Edge(target, 1, ("region", str(start)),
                                        ContinuationMatcher(source, captures)))
            node = target
        end = builder.add_node(rule="R")
        builder.add_edge(node, Edge(end, 1, ("literal", "END"), literal_matcher("END")))
        runs[str(width)] = graph_run(builder.freeze())
    rows = []
    for length in (4, 32, 256):
        field = "a" * length
        for tail in ("END", "BAD"):
            subject = (field + "\t") * 8 + tail
            expected = ("R", {f"f{i}": field for i in range(8)}) if tail == "END" else None
            work = {}
            for mode, run in runs.items():
                actual, counts = observe(run, subject)
                if actual != key(expected):
                    raise AssertionError(("granularity", mode, length, tail, actual))
                work[mode] = counts
            rows.append({"field_length": length, "tail": tail, "work": work,
                         "timings": timings({m: lambda run=run: run(subject, SearchBudget())
                                             for m, run in runs.items()}, count=20)})
    return rows


def scaling():
    """E08: fixed length, disjoint format IDs, controlled shared prefix.

    Build a test trie directly: only literal siblings compete, so there is
    no registry proof or ranking ambiguity. Not a measurement of production
    registry initialization. Cache disabled in both trie variants. The
    sequential control uses identical NOOPT continuation matchers.
    """
    rows = []
    base = {"INT": "[0-9]+"}
    for count in (1, 8, 32, 128, 512):
        for common in (0, 12, 24):
            rules = {f"R{i:04d}": "p" * common + f"{i:04d}" + "p" * (24-common) + " %{INT:n:int}"
                     for i in range(count)}
            prefixes = {}
            builder = GraphBuilder()
            matcher = ContinuationMatcher(r"(?<n>[0-9]+)", (Capture("n", ("n",), "int"),))
            start = perf_counter_ns()
            for rule, raw in rules.items():
                node = 0
                for char in raw.removesuffix("%{INT:n:int}"):
                    k = node, char
                    if k not in prefixes:
                        target = builder.add_node()
                        prefixes[k] = target
                        builder.add_edge(node, Edge(target, 2, ("literal", char), literal_matcher(char)))
                    node = prefixes[k]
                target = builder.add_node(rule=rule)
                builder.add_edge(node, Edge(target, 1, ("motif", "%{INT:n:int}"), matcher))
            graph = builder.freeze()
            compact = compact_literals(graph)
            graph_ms = (perf_counter_ns() - start) / 1e6
            start = perf_counter_ns()
            whole, _ = sequential(compile_selected(base, rules, rules))
            whole_ms = (perf_counter_ns() - start) / 1e6
            runs = {"whole": whole, "trie": graph_run(graph), "compact": graph_run(compact)}
            cases = [(raw.replace("%{INT:n:int}", "42"), (rule, {"n": 42}))
                     for i, (rule, raw) in enumerate(rules.items()) if i in {0, count//2, count-1}]
            cases += [("not a format", None),
                      (next(iter(rules.values())).replace("%{INT:n:int}", "bad"), None)]
            work = {}
            for mode, run in runs.items():
                counts = Counter()
                for subject, expected in cases:
                    actual, observed = observe(run, subject)
                    if actual != key(expected):
                        raise AssertionError(("scaling", count, common, mode, actual))
                    counts.update(observed)
                work[mode] = dict(counts)
            # Distinct successful and rejected batches: no arbitrary mixing
            # of first-rule and last-rule matches into a single throughput.
            measurement = {}
            for cohort, selected in (
                ("success", [s for s, e in cases if e is not None]),
                ("reject", [s for s, e in cases if e is None]),
            ):
                measurement[cohort] = timings({
                    mode: lambda run=run: [run(subject, SearchBudget()) for subject in selected]
                    for mode, run in runs.items()}, count=5)
                for values in measurement[cohort].values():
                    values["median_us_per_subject"] = values["median_us"] / len(selected)
            # Native compilation adds a fourth implementation only where
            # compilation succeeds. Keep large-expression failure explicit.
            start = perf_counter_ns()
            try:
                native, native_size = native_tree(base, rules, graph, pcre2.NOOPT)
            except pcre2.PatternError as exc:
                native_row = {**exc.research_size, "compile_error": str(exc)}
            else:
                native_ms = (perf_counter_ns() - start) / 1e6
                diffs = []
                for subject, expected in cases:
                    actual, _ = native(subject)
                    if actual != key(expected):
                        diffs.append({"subject": subject, "expected": key(expected), "actual": actual})
                native_row = {**native_size, "compile_ms": native_ms, "differences": diffs}
                if not diffs:
                    for cohort, selected in (
                        ("success", [s for s, e in cases if e is not None]),
                        ("reject", [s for s, e in cases if e is None]),
                    ):
                        values = timings({"native": lambda: [native(s, serialize=False) for s in selected]},
                                         count=5)["native"]
                        values["median_us_per_subject"] = values["median_us"] / len(selected)
                        measurement[cohort]["native_unpaired"] = values
            rows.append({"rules": count, "common_literal_chars": common,
                         "nodes": [len(graph.nodes), len(compact.nodes)],
                         "graph_and_compaction_ms": graph_ms, "whole_compile_ms": whole_ms,
                         "work": work, "timings": measurement, "native": native_row,
                         "success_cases": len(cases)-2, "reject_cases": 2})
    return rows



def optional_fields():
    """E09: isolate conservative capture analysis and optional alternatives.

    The two head grammars have disjoint alternatives, identical one-character
    consumption and identical extraction. The second spelling moves the
    capture outside the alternation. Do not force-enable cache eligibility or
    remove the overlapping absent/value alternatives.
    """
    base = {"ALPHA": "[a-z]", "DIGIT": "[0-9]",
            "HEAD": "(?:[a-z]|[0-9])", "FIELD": "[^;]+"}
    rows = []
    for count in (4, 8, 12, 16):
        tail = "".join(f"(?:-|%{{FIELD:f{i}}});" for i in range(count)) + "END"
        variants = {}
        for mode, prefix in (
            ("branch_captures", "(?:%{ALPHA:x}|%{DIGIT:x});"),
            ("factored_capture", "%{HEAD:x};"),
        ):
            rules = {"R": prefix + tail}
            graph, registry = build_motif_graph(base, rules, rules)
            whole, _ = sequential([registry.entries["R"].compiled])
            variants[mode] = (graph, whole)
        row = {"optional_fields": count, "modes": {}}
        for mode, (graph, whole) in variants.items():
            entry = {"nodes": len(graph.nodes), "cache_eligible": len(graph.failure_reusable),
                     "subjects": {}}
            for first in ("a", "1"):
                for suffix in ("END", "BAD"):
                    subject = first + ";" + "-;" * count + suffix
                    golden = ("R", {"x": first}) if suffix == "END" else None
                    observations = {}
                    for kind, run in (("graph", graph_run(graph)),
                                      ("uncached", graph_run(replace(graph, failure_reusable=frozenset()))),
                                      ("whole", whole)):
                        actual, work = observe(run, subject)
                        if actual[1] != record_key(golden):
                            raise AssertionError(("optional-fields extraction", mode, count, actual))
                        if golden is not None and actual != key(golden):
                            raise AssertionError(("optional-fields valid path exhausted", mode, count))
                        observations[kind] = {"error": actual[0], **work}
                    entry["subjects"][first + "_" + suffix] = observations
            row["modes"][mode] = entry
        rows.append(row)
    return rows


def file_path_census(base, complex_, family_graph):
    """E09 corpus attribution: inspect real host captures and actual work."""
    graph, _ = build_motif_graph(base, complex_, ("ZEEK_FILES",))
    path = []
    node = 0
    while graph.nodes[node].edges:
        edges = graph.nodes[node].edges
        if len(edges) != 1:
            raise AssertionError("Expected a single selected rule path")
        edge = edges[0]
        repeats = {}
        if isinstance(edge.matcher, ContinuationMatcher):
            counts = Counter(".".join(c.path) for _, c in edge.matcher._fields)
            repeats = {name: n for name, n in counts.items() if n > 1}
        path.append({"edge": " ".join(edge.order_key), "target": edge.target,
                     "cache_eligible": edge.target in graph.failure_reusable,
                     "repeated_capture_paths": repeats})
        node = edge.target
    rows = []
    for i, (origin, label, subject) in enumerate(family_cases()):
        if i < 44:
            continue
        rows.append({"case": i, "origin": origin, "label": label,
                     **census(family_graph, [(str(i), subject, None)])})
    return {"nodes": len(graph.nodes), "eligible_nodes": len(graph.failure_reusable),
            "path": path, "family_cases": rows}


def partition_feasibility(base, complex_, graph):
    """E10: compile-only frontier; no claim of contextual equivalence.

    When a region exceeds PCRE2's compilation limits, retry each child
    subtree, leaving the incoming edge outside the native region. This is
    an inventory of possible region boundaries, not an execution strategy.
    """
    regions, excluded, failures = [], [], []

    def walk(node, depth):
        try:
            _, size = native_tree(base, complex_, graph, pcre2.NOOPT, start_node=node)
        except pcre2.PatternError as exc:
            failures.append({"node": node, "depth": depth,
                             **exc.research_size, "error": str(exc)})
        else:
            regions.append({"node": node, "depth": depth, **size})
            return
        if graph.nodes[node].accepting:
            excluded.extend(graph.nodes[node].accepting)
        for edge in graph.nodes[node].edges:
            walk(edge.target, depth+1)

    walk(0, 0)
    return {"regions": regions, "uncompiled_accepting_rules": excluded,
            "failed_region_attempts": failures}


def main():
    report("ENV", {"binding": pcre2.__version__, "native": pcre2.__libpcre2_version__})
    report("E02_BINDING", binding())
    report("E03_DELIMITER", delimiter())
    loader = RuleLoader(str(ROOT / "patterns"), False)
    base, complex_ = loader.load()
    if loader.errors:
        raise AssertionError(loader.errors)
    datasets = [
        ("zeek_bro", FAMILY, [(str(i), s, None) for i, (_, _, s) in enumerate(family_cases())]),
        ("apache_bind_syslog", CORPUS, list(corpus_cases())),
    ]
    for label, names, cases in datasets:
        graph, _ = build_motif_graph(base, complex_, names)
        report("E01_CENSUS", {"dataset": label, **census(graph, cases)})
        report("E04_LITERAL", {"dataset": label, **compare_compaction(graph, cases)})
        report("E06_NATIVE", {"dataset": label, "modes": compare_native(base, complex_, graph, cases, label)})
        report("E10_REGIONS", {"dataset": label, **partition_feasibility(base, complex_, graph)})
        if label == "zeek_bro":
            report("E09_FILES", file_path_census(base, complex_, graph))
    names = tuple(f"RULE{i:02d}" for i in range(8))
    definitions = {name: f"event source service instance type{i:02d} %{{INT:n:int}}"
                   for i, name in enumerate(names)}
    graph, _ = build_motif_graph({"INT": "[0-9]+"}, definitions, names)
    cases = [(name, f"event source service instance type{i:02d} 42", (name, {"n": 42}))
             for i, name in enumerate(names)]
    cases += [("early", "not an event", None), ("late", "event source service instance type00 invalid", None)]
    report("E04_LITERAL", {"dataset": "shared_literal", **compare_compaction(graph, cases)})
    for group in DATA["groups"]:
        base, complex_ = classify(DATA["common_definitions"] | group["definitions"] | group["rules"])
        graph, _ = build_motif_graph(base, complex_, group["rules"], overrides=group.get("priority_preferences"))
        cases = [(c["id"], c["subject"],
                  (c["expected_rule"], c["expected_record"]) if c["expected_rule"] is not None else None)
                 for c in group["cases"]]
        report("E06_NATIVE", {"dataset": group["id"],
                              "modes": compare_native(base, complex_, graph, cases, group["id"], True)})
    # A native terminal extraction policy may skip an early conversion
    # resource error when a later literal rejects. Record it explicitly.
    base = {"INT": "[0-9]+"}
    rules = {"R": "%{INT:n:int}!END"}
    graph, _ = build_motif_graph(base, rules, rules)
    report("E06_RESOURCE", compare_native(base, rules, graph,
           [("oversized_late_rejection", "1" * 641 + "!BAD", None)], "resource"))
    report("E05_GRANULARITY", granularity())
    report("E07_STRESS", stress())
    report("E08_SCALING", scaling())
    report("E09_OPTIONAL_FIELDS", optional_fields())


if __name__ == "__main__":
    main()
