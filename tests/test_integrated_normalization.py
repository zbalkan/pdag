"""C07 integrated corpus normalization: explicit, representative entrypoints."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import unittest

from motif_graph_builder import build_motif_graph
from reference_normalizer import CompleteRule
from reference_precedence import make_rule_trace, trace_winner
from rule_loader import RuleLoader
from search_budget import NormalizationResourceError, SearchBudget
from test_canonical_grammar import record_key


ENTRYPOINTS = ("BIND9_QUERYLOG", "HTTPD_COMBINEDLOG", "HTTPD_COMMONLOG",
               "SYSLOG5424LINE", "SYSLOGLINE")
ROOT = Path(__file__).resolve().parents[1]


def cases():
    common = '192.0.2.1 - alice [06/Dec/2026:10:00:00 +0000] "GET /index HTTP/1.1" 200 42'
    http = {
        "source": {"address": "192.0.2.1"}, "user": {"name": "alice"},
        "timestamp": "06/Dec/2026:10:00:00 +0000",
        "url": {"original": "/index"},
        "http": {"request": {"method": "GET"}, "version": "1.1",
                 "response": {"status_code": 200, "body": {"bytes": 42}}},
    }
    combined = common + ' "https://example.org/" "agent/1.0"'
    combined_record = http | {
        "http": http["http"] | {"request": {"method": "GET", "referrer": "https://example.org/"}},
        "user_agent": {"original": "agent/1.0"},
    }
    bind = ("06-Dec-2026 10:00:00 queries: info: client 192.0.2.1#53000 "
            "(example.org): query: example.org IN A + (192.0.2.53)")
    bind_record = {
        "timestamp": "06-Dec-2026 10:00:00",
        "bind": {"log": {"category": "queries", "question": {"name": "example.org", "flags": "+"}}},
        "log": {"level": "info"}, "client": {"ip": "192.0.2.1", "port": 53000},
        "dns": {"question": {"name": "example.org", "class": "IN", "type": "A"}},
        "server": {"ip": "192.0.2.53"},
    }
    syslog = "Dec  6 10:00:00 host sshd[42]: login accepted"
    syslog_record = {"timestamp": "Dec  6 10:00:00", "host": {"hostname": "host"},
                     "process": {"name": "sshd", "pid": 42}, "message": "login accepted"}
    rfc5424 = "<34>1 2026-12-06T10:00:00Z host app 42 ID47 - hello"
    rfc5424_record = {
        "log": {"syslog": {"priority": 34}}, "system": {"syslog": {"version": "1"}},
        "timestamp": "2026-12-06T10:00:00Z", "host": {"hostname": "host"},
        "process": {"name": "app", "pid": 42}, "event": {"code": "ID47"}, "message": "hello",
    }
    return (
        ("apache-common", common, ("HTTPD_COMMONLOG", http)),
        ("apache-combined", combined, ("HTTPD_COMBINEDLOG", combined_record)),
        ("apache-absent-fields",
         '192.0.2.1 - - [06/Dec/2026:10:00:00 +0000] "GET / HTTP/1.1" 204 -',
         ("HTTPD_COMMONLOG", {"source": {"address": "192.0.2.1"},
                            "timestamp": "06/Dec/2026:10:00:00 +0000",
                            "url": {"original": "/"},
                            "http": {"request": {"method": "GET"}, "version": "1.1",
                                     "response": {"status_code": 204}}})),
        ("bind-query", bind, ("BIND9_QUERYLOG", bind_record)),
        ("syslog", syslog, ("SYSLOGLINE", syslog_record)),
        ("syslog-unicode", syslog.replace("login accepted", "é🙂"),
         ("SYSLOGLINE", syslog_record | {"message": "é🙂"})),
        ("syslog5424", rfc5424, ("SYSLOG5424LINE", rfc5424_record)),
        ("apache-truncated", common.rsplit(" ", 2)[0], None),
        ("apache-invalid-status", common.replace(" 200 42", " not-a-status 42"), None),
        ("bind-invalid-port", bind.replace("#53000", "#invalid"), None),
        ("bind-truncated", bind.rsplit(" ", 1)[0], None),
        ("syslog-invalid-timestamp", syslog.replace("10:00:00", "invalid"), None),
        ("syslog5424-invalid-priority", rfc5424.replace("<34>", "<x>"), None),
        ("empty", "", None),
    )


class IntegratedNormalizationTests(unittest.TestCase):
    def test_selected_corpus_entrypoints(self):
        loader = RuleLoader(str(ROOT / "patterns"), False)
        base, complex_ = loader.load()
        self.assertFalse(loader.errors, loader.errors)
        graph, registry = build_motif_graph(base, complex_, ENTRYPOINTS)
        reverse, _ = build_motif_graph(
            dict(reversed(tuple(base.items()))), dict(reversed(tuple(complex_.items()))),
            reversed(ENTRYPOINTS))
        uncached = replace(graph, failure_reusable=frozenset())
        self.assertEqual(registry.entrypoints, ENTRYPOINTS)
        self.assertEqual({name for node in graph.nodes for name in node.accepting}, set(ENTRYPOINTS))
        self.assertEqual(
            [(n.accepting, [(e.target, e.priority, e.order_key) for e in n.edges]) for n in graph.nodes],
            [(n.accepting, [(e.target, e.priority, e.order_key) for e in n.edges]) for n in reverse.nodes])
        refs = {name: CompleteRule(registry.entries[name].compiled.source,
                                   registry.entries[name].compiled.captures, jit=False)
                for name in ENTRYPOINTS}
        traces = {name: make_rule_trace(base, complex_, registry, name) for name in ENTRYPOINTS}
        single = {name: build_motif_graph(base, complex_, (name,))[0] for name in ENTRYPOINTS}
        observations = []
        for label, subject, golden in cases():
            with self.subTest(case=label):
                eligible = {name: value for name, ref in refs.items()
                            if (value := ref.first_valid_record(subject)) is not None}
                for name, variant in single.items():
                    target = (name, eligible[name]) if name in eligible else None
                    self.assertEqual(record_key(variant.normalize_with_rule(subject)), record_key(target))
                if eligible:
                    valid_traces = {name: traces[name](subject) for name in eligible}
                    for name, trace in valid_traces.items():
                        self.assertIsNotNone(trace)
                        self.assertEqual(record_key(trace[1]), record_key(eligible[name]))
                    winner = trace_winner(valid_traces)
                    self.assertEqual(record_key((winner, eligible[winner])), record_key(golden))
                else:
                    self.assertIsNone(golden)
                budget = SearchBudget()
                actual = graph.normalize_with_rule(subject, budget=budget)
                self.assertEqual(record_key(actual), record_key(golden))
                self.assertEqual(record_key(uncached.normalize_with_rule(subject)), record_key(golden))
                self.assertEqual(record_key(reverse.normalize_with_rule(subject)), record_key(golden))
                self.assertEqual(budget.depth, 0)
                observations.append({"case": label, "eligible": sorted(eligible),
                                     "winner": None if actual is None else actual[0],
                                     "calls": budget.calls, "events": budget.events,
                                     "peak_depth": budget.peak_depth,
                                     "cache_entries": budget.failure_cache_entries,
                                     "cache_hits": budget.failure_cache_hits})
        print("C07_CORPUS " + json.dumps(observations, sort_keys=True), flush=True)

        # Share the actual corpus graph across threads, including failures.
        # Each worker gets its own budget and invocation-local cache.
        def run(case):
            label, subject, golden = case
            budget = SearchBudget()
            actual = graph.normalize_with_rule(subject, budget=budget)
            self.assertEqual(budget.depth, 0)
            if golden is not None:
                low = SearchBudget(max_calls=0)
                with self.assertRaises(NormalizationResourceError):
                    graph.normalize_with_rule(subject, budget=low)
                self.assertEqual(low.depth, 0)
                self.assertEqual(record_key(graph.normalize_with_rule(subject)), record_key(golden))
            return record_key(actual)
        workload = cases() * 4
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(run, workload)),
                             [record_key(golden) for _, _, golden in workload])
