"""Investigate the public PCRE2 callout API before choosing boundary semantics."""
import unittest

import pcre2


class CalloutQualification(unittest.TestCase):
    def test_lazy_and_greedy_endpoint_backtracking(self):
        for jit in (False, True):
            for motif, expected in ((".*?", [0, 1, 2, 3]),
                                    (".*", [8, 7, 6, 5, 4, 3])):
                with self.subTest(jit=jit, motif=motif):
                    seen = []
                    def callback(block):
                        seen.append(block.end())
                        return (pcre2.CalloutReturn.PASS
                                if block.group("value") == "abc"
                                else pcre2.CalloutReturn.FAIL)
                    pattern = pcre2.compile(
                        "(?<value>" + motif + ")(?C1)", flags=pcre2.NOOPT,
                        jit=jit, callout=callback
                    )
                    matched = pattern.match("abc:tail")
                    self.assertIsNotNone(matched)
                    self.assertEqual(matched.group("value"), "abc")
                    self.assertEqual(matched.span(), (0, 3))
                    self.assertEqual(seen, expected)

    def test_conversion_can_select_another_internal_capture_assignment(self):
        for jit in (False, True):
            seen = []
            def callback(block):
                value = block.group("number")
                seen.append(value)
                return (pcre2.CalloutReturn.PASS if value.isascii() and value.isdigit()
                        else pcre2.CalloutReturn.FAIL)
            pattern = pcre2.compile(
                r"(?<number>.*?)(?<rest>.*)\z(?C1)", flags=pcre2.NOOPT,
                jit=jit, callout=callback
            )
            matched = pattern.fullmatch("12abc")
            self.assertIsNotNone(matched)
            self.assertEqual(matched.group("number"), "1")
            self.assertEqual(matched.group("rest"), "2abc")
            self.assertEqual(seen[0], "")
            self.assertEqual(seen[-1], "1")

    def test_original_context_and_unicode_offsets(self):
        for jit in (False, True):
            seen = []
            def callback(block):
                seen.append((block.span(), block.group("value")))
                return pcre2.CalloutReturn.PASS
            pattern = pcre2.compile(
                r"(?<=é)(?<value>β)(?C1)", flags=pcre2.NOOPT,
                jit=jit, callout=callback
            )
            matched = pattern.match("éβ!", 1)
            self.assertIsNotNone(matched)
            self.assertEqual(matched.span(), (1, 2))
            self.assertEqual(seen, [((1, 2), "β")])
