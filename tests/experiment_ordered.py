"""C: ordered native batches, with optional narrowly proven prefix factoring.

No graph, ranks, or nested continuations. Only contiguous rule ranges may
share a prefix. A shared prefix must have a unique endpoint and capture
assignment, independent of the suffix. This prototype deliberately accepts
only a small lexical proof fragment; all other rules remain whole.
"""
from dataclasses import replace
import re

import pcre2

from experiment_native import Endpoint, Region, _SIZE_ERRORS
from grok_rule_compiler import GrokRuleCompiler
from motif_graph_builder import _top_level_alternation
from normalization_graph import materialize
from regex_transition import convert
from research_execution import renamed

# A single ASCII class repetition followed by a literal separator outside
# that class has exactly one possible consumption endpoint. No flags,
# assertions, nested captures, or arbitrary regex-language proof.
_DYNAMIC = re.compile(r"\(\?(?:<(?P<group>g[0-9]+)>|:)(?P<cls>\[(?:a-z|A-Z|0-9|A-Za-z|A-Za-z0-9)\])\+\)(?P<sep> |:|;|,|/|\\t)")
_LITERAL = re.compile(r"[A-Za-z0-9 _:/,;-]+")


def prefix(rule):
    if _top_level_alternation(rule.source):
        return "", ()
    match = _DYNAMIC.match(rule.source)
    if match:
        sep = "\t" if match["sep"] == r"\t" else match["sep"]
        tail = rule.source[match.end():]
        # A quantified separator or ignored syntax before a quantifier
        # invalidates the unique-prefix proof. Accept only an explicit
        # next consuming atom/group or the end of the expression.
        safe_tail = not tail or tail[0] in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 _:/,;-" or tail.startswith(("(?<", "(?:"))
        if safe_tail and not re.fullmatch(match["cls"], sep):
            fields = tuple(c for c in rule.captures if c.group == match["group"])
            if match["group"] is None or len(fields) == 1:
                return match[0], fields
    match = _LITERAL.match(rule.source)
    if match:
        end = match.end()
        # The last literal may be quantified, including after ignored
        # syntax or option changes. Do not factor in these cases.
        tail = rule.source[end:]
        if not tail or tail.startswith(("(?<", "(?:")):
            return match[0], ()
    return "", ()


class OrderedBatches:
    def __init__(self, base, rules, names, priorities=None, *, factor=False,
                 flags=pcre2.NOOPT, jit=False):
        names = tuple(names)
        priorities = dict(priorities or {})
        if not names or len(set(names)) != len(names) or priorities.keys() - set(names):
            raise ValueError("Invalid experimental rule order")
        compiler = GrokRuleCompiler(base, rules)
        compiled = [compiler.compile_rule(n, jit=False) for n in
                    sorted(names, key=lambda n: (-priorities.get(n, 0), n))]
        self.regions = []
        attempts = 0
        failures = []
        shared = 0
        source_chars = 0

        def build(items):
            nonlocal attempts, shared, source_chars
            endpoints = []
            serial = 0
            shared_here = 0

            def allocate(fields):
                nonlocal serial
                mapping = {}
                for c in fields:
                    mapping[c.group] = f"f{serial}"
                    serial += 1
                return mapping, tuple(replace(c, group=mapping[c.group]) for c in fields)

            def terminal(rule, cut="", common=(), mapping=None):
                mapping = dict(mapping or {})
                remaining = tuple(c for c in rule.captures if c.group not in mapping)
                tailmap, fields = allocate(remaining)
                mapping.update(tailmap)
                source = renamed(rule.source[len(cut):], mapping)
                i = len(endpoints)
                endpoints.append(Endpoint(rule.name, None, common + fields))
                return "(?:" + source + r")\z(?C'" + str(i) + "')"

            options = []
            i = 0
            while i < len(items):
                p, fields = prefix(items[i]) if factor else ("", ())
                j = i + 1
                if p:
                    while j < len(items) and prefix(items[j]) == (p, fields):
                        j += 1
                if j - i > 1:
                    mapping, common = allocate(fields)
                    options.append(renamed(p, mapping) + "(?:" + "|".join(
                        terminal(rule, p, common, mapping) for rule in items[i:j]) + ")")
                    shared_here += j - i - 1
                else:
                    options.append(terminal(items[i]))
                i = j
            source = "(?:" + "|".join(options) + ")"
            attempts += 1
            if len(source) > 1_000_000 and len(items) > 1:
                failures.append((len(items), "source_bound"))
            else:
                try:
                    region = Region(source, endpoints, flags, jit)
                except pcre2.PatternError as exc:
                    if exc.code not in _SIZE_ERRORS or len(items) == 1:
                        raise
                    failures.append((len(items), exc.code))
                else:
                    self.regions.append(region)
                    shared += shared_here
                    source_chars += len(source)
                    return
            mid = len(items) // 2
            build(items[:mid])
            build(items[mid:])

        build(compiled)
        self.regions = tuple(self.regions)
        self.metadata = {"rules": len(compiled), "regions": len(self.regions),
                         "batch_sizes": [len(r.endpoints) for r in self.regions],
                         "compile_attempts": attempts, "size_failures": failures,
                         "shared_prefix_occurrences": shared, "source_chars": source_chars,
                         "jit_requested": jit, "flags": int(flags)}

    def run(self, subject, budget):
        def resume(endpoint, end, raw):
            if end != len(subject):
                raise RuntimeError("Partial terminal acceptance")
            try:
                assignments = tuple((c.path, convert(value, c.conversion)) for c, value in raw)
            except ValueError:
                return None
            record = materialize(assignments)
            return None if record is None else (endpoint.rule, record)
        for region in self.regions:
            value = region.visit(subject, 0, budget, resume)
            if value is not None:
                return value
        return None
