"""M16-M18: test-only qualification of continuation with pcre2 0.7.1.

Use the public binding, interpreted matching, and invocation-local callbacks.
Do not enable nested JIT: the binding does not expose separate JIT stacks.
This is a research harness, not a production matcher or graph implementation.
"""
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from dataclasses import dataclass
import json
import statistics
import time
import unittest

import pcre2


class BudgetExceeded(RuntimeError):
    pass


@dataclass
class Work:
    calls: int = 0
    events: int = 0
    depth: int = 0
    peak_depth: int = 0
    max_events: int = 100_000
    max_depth: int = 32


class Probe:
    """One compiled expression; callbacks dispatch to the active invocation."""

    def __init__(self, source):
        self.active = ContextVar("probe_callback")
        self.pattern = pcre2.compile(
            "(?:" + source + r")(?C1)", flags=pcre2.NOOPT,
            jit=False, callout=self.dispatch
        )

    def dispatch(self, block):
        return self.active.get()(block)

    def invoke(self, subject, offset, work, visit, skip=0, capture_indices=None):
        if not 0 <= offset <= len(subject):
            raise ValueError("Invalid offset")
        if work.depth >= work.max_depth:
            raise BudgetExceeded("continuation depth")
        work.calls += 1
        work.depth += 1
        work.peak_depth = max(work.depth, work.peak_depth)
        seen = 0
        error = None

        def callback(block):
            nonlocal seen, error
            try:
                work.events += 1
                if work.events > work.max_events:
                    raise BudgetExceeded("candidate events")
                seen += 1
                if seen <= skip:
                    return pcre2.CalloutReturn.FAIL
                start, end = block.span()
                if start != offset or not offset <= end <= len(subject):
                    raise AssertionError(("unexpected span", start, end, offset))
                # Copy values while the native callback is active.
                groups = (block.groups() if capture_indices is None else
                          tuple(block[i] for i in capture_indices))
                candidate = (end, groups)
                return (pcre2.CalloutReturn.PASS if visit(candidate)
                        else pcre2.CalloutReturn.FAIL)
            except BaseException as exc:
                error = exc
                return pcre2.CalloutReturn.ABORT

        token = self.active.set(callback)
        try:
            try:
                match = self.pattern.match(subject, offset)
            except Exception:
                if error is not None:
                    raise error
                raise
            if error is not None:
                raise error
            return match is not None
        finally:
            self.active.reset(token)
            work.depth -= 1


def enumerate_candidates(source, subject, offset=0):
    probe = Probe(source)
    values = []
    matched = probe.invoke(subject, offset, Work(),
                           lambda candidate: values.append(candidate) or False)
    if matched:
        raise AssertionError("all candidates were rejected")
    return values


STRATEGIES = ("eager", "replay", "continuation")


class Trial:
    def __init__(self, source, tails):
        self.root = Probe(source)
        self.tails = [(name, Probe("(?:" + tail + r")\z"))
                      for name, tail in tails]

    def run(self, strategy, subject, work=None):
        work = Work() if work is None else work
        result = None

        def visit(candidate):
            nonlocal result
            end, values = candidate
            for name, tail in self.tails:
                def finish(other):
                    nonlocal result
                    result = (name, end, values, other[1])
                    return True
                if tail.invoke(subject, end, work, finish):
                    return True
            return False

        if strategy == "continuation":
            self.root.invoke(subject, 0, work, visit)
        elif strategy == "eager":
            candidates = []
            self.root.invoke(subject, 0, work,
                             lambda c: candidates.append(c) or False)
            for candidate in candidates:
                if visit(candidate):
                    break
        elif strategy == "replay":
            skip = 0
            while True:
                candidate = []
                if not self.root.invoke(subject, 0, work,
                                        lambda c: candidate.append(c) or True,
                                        skip):
                    break
                if visit(candidate[0]):
                    break
                skip += 1
        else:
            raise ValueError(strategy)
        return result, work


class BindingContinuationTests(unittest.TestCase):
    def test_candidate_order_and_context(self):
        cases = [
            ("(a*)", "aaab", 0, [(i, ("a"*i,)) for i in range(3,-1,-1)]),
            ("(a*?)", "aaab", 0, [(i, ("a"*i,)) for i in range(4)]),
            ("(a?)", "b", 0, [(0, ("",))]),
            ("(a|ab)", "ab", 0, [(1, ("a",)), (2, ("ab",))]),
            ("((?>a*))", "aaab", 0, [(3, ("aaa",))]),
            ("(a*+)", "aaab", 0, [(3, ("aaa",))]),
            ("(?:(a)|(a))", "a", 0, [(1, ("a",None)), (1, (None,"a"))]),
            ("(?<=x)(a)", "xa", 1, [(2, ("a",))]),
            ("(?=a)()", "xa", 1, [(1, ("",))]),
            ("(.*?)", "é🙂x", 0, [(i, ("é🙂x"[:i],)) for i in range(4)]),
            ("(?<=é)(🙂)", "é🙂x", 1, [(2, ("🙂",))]),
            ("(a)", "xa", 0, []),
        ]
        for source, subject, offset, expected in cases:
            with self.subTest(source=source, subject=subject, offset=offset):
                self.assertEqual(enumerate_candidates(source, subject, offset),
                                 expected)

    def test_candidate_first_selection(self):
        trial = Trial("(a*?)", [("A", "(b)"), ("B", "(ab)")])
        for strategy in STRATEGIES:
            with self.subTest(strategy=strategy):
                result, _ = trial.run(strategy, "ab")
                self.assertEqual(result, ("B", 0, ("",), ("ab",)))

    def test_conversion_and_same_endpoint_rejection(self):
        probe = Probe("(.*?)")
        tail = Probe(r"(.*)\z")
        result = []
        work = Work()

        def visit(candidate):
            end, (value,) = candidate
            if not value.isascii() or not value.isdecimal():
                return False
            return tail.invoke("12abc", end, work,
                               lambda c: result.append((int(value), c[1][0])) or True)

        self.assertTrue(probe.invoke("12abc", 0, work, visit))
        self.assertEqual(result, [(1, "2abc")])
        probe = Probe("(?:(a)|(a))")
        self.assertTrue(probe.invoke("a", 0, Work(),
                                     lambda c: c == (1, (None, "a"))))

    def test_same_pattern_reentry_and_depth_budget(self):
        probe = Probe("(a)")
        def run(length, limit):
            work = Work(max_depth=limit)
            subject = "a"*length
            def walk(offset):
                if offset == length:
                    return True
                return probe.invoke(subject, offset, work, lambda c: walk(c[0]))
            try:
                return walk(0), work
            finally:
                self.assertEqual(work.depth, 0)

        ok, work = run(16, 32)
        self.assertTrue(ok)
        self.assertEqual((work.calls, work.events, work.peak_depth), (16,16,16))
        with self.assertRaisesRegex(BudgetExceeded, "continuation depth"):
            run(17, 16)
        self.assertTrue(run(16, 16)[0])

    def test_abort_is_not_no_match_and_state_is_restored(self):
        probe = Probe("(a*)")
        with self.assertRaisesRegex(BudgetExceeded, "candidate events"):
            probe.invoke("aaaa", 0, Work(max_events=2), lambda c: False)
        def fail(_):
            raise RuntimeError("sentinel")
        with self.assertRaisesRegex(RuntimeError, "sentinel"):
            probe.invoke("a", 0, Work(), fail)
        self.assertTrue(probe.invoke("a", 0, Work(), lambda c: c == (1, ("a",))))

    def test_concurrent_shared_pattern(self):
        trial = Trial("(a*?)", [("A", "(b)")])
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(
                lambda n: trial.run("continuation", "a"*n+"b")[0], range(1,33)))
        self.assertEqual(results, [("A", n, ("a"*n,), ("b",)) for n in range(1,33)])

    def test_work_counts_and_measurement(self):
        # Timing is diagnostic only; correctness and work counts are assertions.
        rows = []
        for n in (8, 32, 128):
            for name, source, tail, subject, expected in (
                ("early", "(a*)", "(b)", "a"*n+"b", ("R", n, ("a"*n,), ("b",))),
                ("late", "(a*?)", "(b)", "a"*n+"b", ("R", n, ("a"*n,), ("b",))),
                ("fail", "(a*)", "(b)", "a"*n+"c", None),
            ):
                trial = Trial(source, [("R", tail)])
                results = {}
                for strategy in STRATEGIES:
                    result, work = trial.run(strategy, subject)
                    self.assertEqual(result, expected)
                    results[strategy] = {"calls": work.calls, "events": work.events,
                                         "peak_depth": work.peak_depth}
                k = n+1
                # Successful suffix contributes one event, failed suffix zero.
                if name == "early":
                    expected_events = (k+1, 2, 2)
                elif name == "late":
                    expected_events = (k+1, k*(k+1)//2+1, k+1)
                else:
                    expected_events = (k, k*(k+1)//2+k, k)
                self.assertEqual(tuple(results[s]["events"] for s in STRATEGIES),
                                 expected_events)
                samples = {s: [] for s in STRATEGIES}
                for round_index in range(5):
                    order = STRATEGIES[round_index%3:] + STRATEGIES[:round_index%3]
                    for strategy in order:
                        count = 3 if strategy == "replay" and n == 128 else 10
                        start = time.perf_counter_ns()
                        for _ in range(count):
                            trial.run(strategy, subject)
                        samples[strategy].append((time.perf_counter_ns()-start)/count/1000)
                for strategy in STRATEGIES:
                    results[strategy]["median_us"] = statistics.median(samples[strategy])
                    results[strategy]["samples_us"] = samples[strategy]
                rows.append({"workload": name, "n": n, "strategies": results})
        print("M16_BINDING " + json.dumps({
            "binding": pcre2.__version__, "pcre2": str(pcre2.__libpcre2_version__),
            "jit": False, "rows": rows
        }), flush=True)


if __name__ == "__main__":
    unittest.main()
