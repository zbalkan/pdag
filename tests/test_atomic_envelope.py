"""M22: conservative atomic-envelope fast path, test-only.

Recognise a deliberately small lexical subset, not motif names. An optional
fixed negative character-class lookbehind precedes one atomic group, enclosed
only by unquantified capture/noncapture wrappers. No other external choices.
"""
import json
import re
import statistics
import time
import unittest

import pcre2
from test_binding_continuation import Probe, Work, BudgetExceeded
from test_zeek_motif_pilot import Pilot, fixtures, record_key

# Restrict the atomic body to ordinary ASCII character classes, literals,
# noncapturing groups, alternation and simple quantifiers. Reject options,
# references, assertions, verbs, escapes and named captures inside the body.
TOKEN = re.compile(r"\[[A-Za-z0-9.+-]+\]|\\\.|\(\?:|\((?!\?)|[A-Za-z0-9.+*?|)-]")
WRAPPER = re.compile(r"\(\?:|\(\?<g[0-9]+>")
LOOKBEHIND = re.compile(r"\(\?<!\[[A-Za-z0-9.+-]+\]\)")


def atomic_envelope(source):
    wrappers = 0
    while (m := WRAPPER.match(source)):
        wrappers += 1
        source = source[m.end():]
    if wrappers:
        if not source.endswith(")" * wrappers):
            return False
        source = source[:-wrappers]
    if (m := LOOKBEHIND.match(source)):
        source = source[m.end():]
    if not source.startswith("(?>"):
        return False
    depth = 1
    i = 3
    while i < len(source):
        m = TOKEN.match(source, i)
        if m is None:
            return False
        token = m[0]
        if token in ("(", "(?:"):
            depth += 1
        elif token == ")":
            depth -= 1
            if depth == 0:
                return m.end() == len(source)
        i = m.end()
    return False


class AtomicProbe(Probe):
    def __init__(self, source):
        super().__init__(source)
        if not atomic_envelope(source):
            raise ValueError("Unqualified atomic envelope")
        self.ordinary = pcre2.compile(source, flags=pcre2.NOOPT, jit=False)

    def direct(self, subject, offset, work, visit, skip=0, capture_indices=None):
        if skip:
            raise ValueError("Replay is not supported by this fast path")
        if not 0 <= offset <= len(subject):
            raise ValueError("Invalid offset")
        if work.depth >= work.max_depth:
            raise BudgetExceeded("continuation depth")
        work.calls += 1
        work.depth += 1
        work.peak_depth = max(work.depth, work.peak_depth)
        try:
            match = self.ordinary.match(subject, offset)
            if match is None:
                return False
            work.events += 1
            if work.events > work.max_events:
                raise BudgetExceeded("candidate events")
            start, end = match.span()
            if start != offset or not offset <= end <= len(subject):
                raise AssertionError("Invalid match span")
            groups = (match.groups() if capture_indices is None else
                      tuple(match.group(i) for i in capture_indices))
            return bool(visit((end, groups)))
        finally:
            work.depth -= 1


class AtomicEnvelopeTests(unittest.TestCase):
    def test_recognizer_and_differential(self):
        for source in ("(?<g0>(?>a*))", "(?:(?<![0-9])(?>[0-9]+))",
                       "(?<g0>(?>a|ab))", "(?>a?)"):
            self.assertTrue(atomic_envelope(source), source)
            probe = AtomicProbe(source)
            for subject in ("", "a", "ab", "aaa", "12", "éa", "x12"):
                for offset in range(len(subject)+1):
                    for accept in (False, True):
                        outcomes = []
                        for method in (probe.invoke, probe.direct):
                            candidates = []
                            work = Work()
                            result = method(subject, offset, work,
                                            lambda c: candidates.append(c) or accept)
                            outcomes.append((result, candidates, work))
                        self.assertEqual(*outcomes)
        for source in ("a*", "(?>a*)b", "(?>a*)|b", "(?>a*)?",
                       "(?:(?>a*)|b)", "(?>a)(?>b)", "(?>a\\1)",
                       "(?>a(?=b))", "(?>a)(?<g0>b)", "(?>a*)$",
                       "(?>a)(*ACCEPT)", "(?>a(?i)b)"):
            self.assertFalse(atomic_envelope(source), source)

    def test_paired_pilot(self):
        pilot = Pilot()
        qualified = {}
        for key, motif in pilot.motifs.items():
            source = motif.probe.pattern.pattern
            # Probe wraps the original source in (?:...) followed by (?C1).
            if not source.startswith("(?:") or not source.endswith(")(?C1)"):
                raise AssertionError("Probe wrapper changed")
            source = source[3:-6]
            if atomic_envelope(source):
                probe = AtomicProbe(source)
                qualified[key] = (motif.probe, probe)
        self.assertEqual(set(qualified), {("motif", "%{NUMBER:timestamp}")})
        def mode(direct):
            for key, (original, probe) in qualified.items():
                probe.invoke = probe.direct
                pilot.motifs[key].probe = probe if direct else original
        cases = fixtures()
        mode(False)
        baseline = [pilot.run("shared", s) for _,_,s in cases]
        mode(True)
        self.assertEqual(record_key(baseline),
                         record_key([pilot.run("shared", s) for _,_,s in cases]))
        cohorts = {
            "conn": [s for o,l,s in cases if o=="ZEEK_CONN" and l=="sample"],
            "dns": [s for o,l,s in cases if o=="ZEEK_DNS" and l=="sample"],
            "invalid": [s for (_,_,s),(r,_) in zip(cases,baseline) if r is None],
        }
        rows = {}
        for name, subjects in cohorts.items():
            samples = {"callback": [], "direct": []}
            for i in range(9):
                for direct in ((False,True) if i%2==0 else (True,False)):
                    mode(direct)
                    start = time.perf_counter_ns()
                    for _ in range(10):
                        for subject in subjects:
                            pilot.run("shared", subject)
                    samples["direct" if direct else "callback"].append(
                        (time.perf_counter_ns()-start)/10/len(subjects)/1000)
            rows[name] = {"samples_us": samples,
                          "median_us": {k:statistics.median(v) for k,v in samples.items()}}
        mode(False)
        print("M22_ATOMIC "+json.dumps({"qualified":[str(k) for k in qualified],
              "cases":len(cases),"cohorts":rows}), flush=True)


if __name__ == "__main__":
    unittest.main()
