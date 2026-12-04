"""M21: paired capture retrieval experiment on the unchanged M20 graph."""
import json
import statistics
import time
import unittest

from test_binding_continuation import Probe, Work
from test_zeek_motif_pilot import Pilot, fixtures, record_key


class SelectiveCaptureTests(unittest.TestCase):
    def test_capture_projection(self):
        probe = Probe("(?:(a)|(a))()")
        for indices, expected in (
            (None, [(1, ("a", None, "")), (1, (None, "a", ""))]),
            ((2, 3), [(1, (None, "")), (1, ("a", ""))]),
            ((), [(1, ()), (1, ())]),
        ):
            actual = []
            self.assertFalse(probe.invoke("a", 0, Work(),
                lambda c: actual.append(c) or False, capture_indices=indices))
            self.assertEqual(actual, expected)

    def test_paired_zeek_measurement(self):
        pilot = Pilot()
        # Same compiled objects and graph in both modes. Adapt the projected
        # tuple back to the original positional interface for this control.
        originals = {}
        counts = {}
        for key, motif in pilot.motifs.items():
            probe = motif.probe
            originals[key] = probe.invoke
            indices = tuple(sorted({index + 1 for index, _ in motif.fields}))
            counts[str(key)] = [probe.pattern.groups, len(indices)]

            def projected(subject, offset, work, visit, skip=0,
                          original=probe.invoke, indices=indices,
                          size=probe.pattern.groups):
                def restore(candidate):
                    end, values = candidate
                    groups = [None] * size
                    for index, value in zip(indices, values):
                        groups[index - 1] = value
                    return visit((end, groups))
                return original(subject, offset, work, restore, skip,
                                capture_indices=indices)
            motif.projected = projected

        def mode(selective):
            for key, motif in pilot.motifs.items():
                motif.probe.invoke = motif.projected if selective else originals[key]

        cases = fixtures()
        mode(False)
        baseline = [pilot.run("shared", s) for _, _, s in cases]
        mode(True)
        actual = [pilot.run("shared", s) for _, _, s in cases]
        self.assertEqual(record_key(actual), record_key(baseline))
        cohorts = {
            "conn": [s for o,l,s in cases if o == "ZEEK_CONN" and l == "sample"],
            "dns": [s for o,l,s in cases if o == "ZEEK_DNS" and l == "sample"],
            "invalid": [s for (_,_,s), (r,_) in zip(cases, baseline) if r is None],
        }
        rows = {}
        for name, subjects in cohorts.items():
            samples = {"all": [], "selective": []}
            for i in range(9):
                for selective in (False, True) if i % 2 == 0 else (True, False):
                    mode(selective)
                    start = time.perf_counter_ns()
                    for _ in range(10):
                        for subject in subjects:
                            pilot.run("shared", subject)
                    samples["selective" if selective else "all"].append(
                        (time.perf_counter_ns()-start)/10/len(subjects)/1000)
            rows[name] = {"samples_us": samples,
                          "median_us": {k: statistics.median(v) for k,v in samples.items()}}
        mode(False)
        print("M21_CAPTURE " + json.dumps({"cases": len(cases),
            "group_counts": counts, "cohorts": rows}), flush=True)


if __name__ == "__main__":
    unittest.main()
