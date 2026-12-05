import unittest
from concurrent.futures import ThreadPoolExecutor

import pcre2

from continuation_matcher import ContinuationMatcher, SearchBudget
from normalization_graph import Candidate, materialize
from regex_transition import Capture, NormalizationResourceError


class ContinuationMatcherTests(unittest.TestCase):
    def test_native_order_and_original_offsets(self):
        for source, expected in (("(?<v>a*)", [3, 2, 1, 0]),
                                 ("(?<v>a*?)", [0, 1, 2, 3])):
            matcher = ContinuationMatcher(source, (Capture("v", ("v",)),))
            candidates = []
            self.assertFalse(matcher.visit("aaab", 0, SearchBudget(),
                                           lambda c: candidates.append(c) or False))
            self.assertEqual([c.end for c in candidates], expected)
        matcher = ContinuationMatcher("(?<=é)(?<v>🙂)")
        self.assertTrue(matcher.visit("é🙂", 1, SearchBudget(),
                                      lambda c: c == Candidate(2)))

    def test_same_endpoint_conversion_and_conflict(self):
        matcher = ContinuationMatcher(
            "(?:(?<bad>a)|(?<good>a))",
            (Capture("bad", ("v",), "int"), Capture("good", ("v",))),
            terminal=True)
        seen = []
        self.assertTrue(matcher.visit("a", 0, SearchBudget(),
                                     lambda c: seen.append(c) or True))
        self.assertEqual(seen, [Candidate(1, ((("v",), "a"),))])
        matcher = ContinuationMatcher("(?:(?<a>x)|(?<b>x))",
                                      (Capture("a", ("v",)), Capture("b", ("w",))))
        seen = []
        def accept(c):
            record = materialize(((("v",), "y"),) + c.assignments)
            seen.append(record)
            return record is not None
        self.assertTrue(matcher.visit("x", 0, SearchBudget(), accept))
        self.assertEqual(seen, [None, {"v": "y", "w": "x"}])

    def test_candidate_first_nested_continuation(self):
        root = ContinuationMatcher("(?<v>a*?)", (Capture("v", ("v",)),))
        tails = [ContinuationMatcher("b", terminal=True),
                 ContinuationMatcher("ab", terminal=True)]
        budget = SearchBudget()
        seen = []
        def visit(c):
            for i, tail in enumerate(tails):
                if tail.visit("ab", c.end, budget,
                              lambda _: seen.append((i, c)) or True):
                    return True
            return False
        self.assertTrue(root.visit("ab", 0, budget, visit))
        self.assertEqual(seen, [(1, Candidate(0, ((("v",), ""),)))])
        self.assertEqual(budget.depth, 0)

    def test_limits_and_recovery(self):
        matcher = ContinuationMatcher("a*?")
        for budget in (SearchBudget(max_events=0), SearchBudget(max_calls=0),
                       SearchBudget(max_depth=0)):
            with self.assertRaises(NormalizationResourceError):
                matcher.visit("a", 0, budget, lambda _: True)
            self.assertEqual(budget.depth, 0)
        budget = SearchBudget(max_depth=1)
        with self.assertRaises(NormalizationResourceError):
            matcher.visit("a", 0, budget,
                          lambda c: matcher.visit("a", c.end, budget, lambda _: True))
        self.assertEqual(budget.depth, 0)
        def fail(_):
            raise RuntimeError("continuation failure")
        with self.assertRaisesRegex(RuntimeError, "continuation failure"):
            matcher.visit("a", 0, SearchBudget(), fail)
        self.assertTrue(matcher.visit("a", 0, SearchBudget(), lambda _: True))
        integer = ContinuationMatcher("(?<v>[0-9]+)", (Capture("v", ("v",), "int"),))
        with self.assertRaises(NormalizationResourceError):
            integer.visit("9"*641, 0, SearchBudget(), lambda _: True)

    def test_reentry_and_concurrent_invocations(self):
        matcher = ContinuationMatcher("(?<v>.)", (Capture("v", ("v",)),))
        def run(text):
            budget = SearchBudget()
            seen = []
            def visit(c):
                seen.extend(c.assignments)
                return c.end == len(text) or matcher.visit(text, c.end, budget, visit)
            self.assertTrue(matcher.visit(text, 0, budget, visit))
            self.assertEqual(budget.depth, 0)
            return "".join(value for _, value in seen)
        subjects = ["é🙂" + str(i) for i in range(32)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(run, subjects)), subjects)

    def test_native_resource_limits_before_callout(self):
        for source, subject, code, limit in (
            ("ok|(?:a+)+b", "a"*30, -47, "match"),
            ("ok|(?:a|b)+c", "a"*1500 + "c", -53, "depth"),
            # Guard the capture-heavy branch so the ordinary no-match probe
            # can reject it without exhausting the native heap again.
            ("ok|x" + "()"*800 + "(?:a|b)+c", "x" + "a"*100 + "c", -63, "heap"),
        ):
            with self.subTest(limit=limit):
                matcher = ContinuationMatcher(source, terminal=True)
                budget = SearchBudget()
                def forbidden(_):
                    self.fail("Native limit must occur before any candidate")
                with self.assertRaisesRegex(NormalizationResourceError, f"Native PCRE2 {limit} limit") as raised:
                    matcher.visit(subject, 0, budget, forbidden)
                self.assertIsInstance(raised.exception.__cause__, pcre2.LibraryError)
                self.assertEqual(raised.exception.__cause__.code, code)
                self.assertEqual((budget.events, budget.depth), (0, 0))
                self.assertTrue(matcher.visit("ok", 0, SearchBudget(), lambda _: True))
                self.assertFalse(matcher.visit("z", 0, SearchBudget(), forbidden))

    def test_nested_native_limit_propagates(self):
        outer = ContinuationMatcher("x")
        inner = ContinuationMatcher("(?:a+)+b", terminal=True)
        budget = SearchBudget()
        subject = "x" + "a"*30
        with self.assertRaisesRegex(NormalizationResourceError, "Native PCRE2 match limit") as raised:
            outer.visit(subject, 0, budget,
                        lambda c: inner.visit(subject, c.end, budget, lambda _: True))
        self.assertEqual(raised.exception.__cause__.code, -47)
        self.assertEqual((budget.events, budget.calls, budget.depth), (1, 2, 0))
        self.assertTrue(outer.visit("x", 0, SearchBudget(), lambda _: True))
