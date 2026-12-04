"""M23: deterministic work census and Python profiling of rejected paths.

cProfile timings are diagnostic, not benchmark latency or native PCRE2
instruction counts. Inclusive times overlap for nested continuations.
"""
import cProfile
import json
import pstats
import unittest

from test_zeek_motif_pilot import Pilot, fixtures, record_key


def profile_rows(profile):
    rows = []
    for (filename, line, name), (primitive, calls, own, cumulative, _) in (
            pstats.Stats(profile).stats.items()):
        rows.append({"file": filename.replace("\\", "/").rsplit("/", 1)[-1],
                     "line": line, "function": name, "calls": calls,
                     "primitive": primitive, "own_s": own,
                     "inclusive_s": cumulative})
    return sorted(rows, key=lambda row: -row["own_s"])


class FailedPathProfileTests(unittest.TestCase):
    def test_failed_path_profile(self):
        pilot = Pilot()
        rejected = [(origin, label, subject) for origin, label, subject in fixtures()
                    if not pilot.all_reference(subject)]
        self.assertEqual(len(rejected), 12)
        observations = []
        # Count per-transition attempts and candidate events without changing
        # matcher outcomes. Nested work must not be attributed to its parent.
        counts = {}
        originals = {}
        for key, motif in pilot.motifs.items():
            original = motif.probe.invoke
            originals[key] = original

            def traced(subject, offset, work, visit, skip=0,
                       capture_indices=None, key=key, original=original):
                row = counts.setdefault(str(key), {"attempts": 0, "events": 0,
                    "accepted": 0, "rejected": 0, "capture_slots": 0,
                    "candidate_free_attempts": 0})
                row["attempts"] += 1
                seen = 0
                def candidate(value):
                    nonlocal seen
                    seen += 1
                    row["events"] += 1
                    row["capture_slots"] += len(value[1])
                    accepted = visit(value)
                    row["accepted" if accepted else "rejected"] += 1
                    return accepted
                result = original(subject, offset, work, candidate, skip,
                                  capture_indices=capture_indices)
                row["candidate_free_attempts"] += int(seen == 0)
                return result
            motif.probe.traced = traced

        for origin, label, subject in rejected:
            baseline = pilot.run("shared", subject)
            counts.clear()
            for motif in pilot.motifs.values():
                motif.probe.invoke = motif.probe.traced
            actual = pilot.run("shared", subject)
            for key, motif in pilot.motifs.items():
                motif.probe.invoke = originals[key]
            self.assertEqual(record_key(actual), record_key(baseline))
            self.assertIsNone(actual[0])
            self.assertEqual(sum(r["attempts"] for r in counts.values()),
                             actual[1]["calls"])
            self.assertEqual(sum(r["events"] for r in counts.values()),
                             actual[1]["events"])
            observations.append({"origin": origin, "label": label,
                                 "work": actual[1], "motifs": dict(counts)})
        profiles = {}
        for mode in ("whole", "independent", "shared"):
            profile = cProfile.Profile()
            def run():
                for _ in range(50):
                    for _, _, subject in rejected:
                        result, _ = pilot.run(mode, subject)
                        self.assertIsNone(result)
            profile.runcall(run)
            rows = profile_rows(profile)
            profiles[mode] = {"records": 50*len(rejected),
                              "total_own_s": sum(r["own_s"] for r in rows),
                              "functions": rows}
        print("M23_PROFILE " + json.dumps({"cases": observations,
                                          "profiles": profiles}), flush=True)


if __name__ == "__main__":
    unittest.main()
