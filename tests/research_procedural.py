"""Executable Phase I research, and optional live liblognorm differential."""
import argparse
import json
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
from time import perf_counter_ns
from statistics import median
import unittest

from procedural_pdag import Motif, ProceduralPDAG, Work, endpoint, field, independent, lit
from search_budget import NormalizationResourceError


def primitive_cases():
    return (
        ("number", b"", b"12x", 2), ("number", b"", b"-12", None),
        ("number", b"", b"001", 3), ("number", b"", b"", None),
        ("word", b"", b"a\tb c", 3), ("word", b"", b" a", None),
        ("whitespace", b"", b"\t \rx", 3), ("whitespace", b"", b"x", None),
        ("char-to", b";,", b"abc;d", 3), ("char-to", b";,", b",abc", None),
        ("char-to", b";,", b"abc", None),
        ("ipv4", b"", b"001.2.3.004x", 11), ("ipv4", b"", b"256.2.3.4", None),
        ("ipv4", b"", b"1.2.3.4444", None), ("ipv4", b"", b"1.2.3.1234", 9),
        ("ipv4", b"", b"1.2.3", None),
        ("rest", b"", b"", 0), ("rest", b"", b"abc", 3),
        ("literal", b"ab", b"abc", 2), ("literal", b"ab", b"a", None),
    )


def basic_rules():
    return {
        "LOGIN": (lit("login "), field("word", "user"), lit(" port="), field("number", "port")),
        "FAILED": (lit("login "), field("word", "user"), lit(" failed")),
        "LOGOUT": (lit("logout "), field("word", "user")),
        "NUM": (lit("val "), field("number", "number"), lit(" end")),
        "WORD": (lit("val "), field("word", "word"), lit(" stop")),
        "IP": (lit("ip "), field("ipv4", "ip"), lit("!")),
        "CHAR": (lit("char "), field("char-to", "value", b";"), lit(";")),
        "REST": (lit("rest "), field("rest", "tail")),
        "SPACE": (lit("space"), field("whitespace", "ws"), lit("end")),
    }


def basic_cases():
    return (
        (b"login alice port=42", ("LOGIN", {"user":"alice", "port":"42"})),
        (b"login alice failed", ("FAILED", {"user":"alice"})),
        (b"logout a\tb", ("LOGOUT", {"user":"a\tb"})),
        (b"val 12 end", ("NUM", {"number":"12"})),
        (b"val 12 stop", ("WORD", {"word":"12"})),
        (b"val 12x stop", ("WORD", {"word":"12x"})),
        (b"ip 001.2.3.004!", ("IP", {"ip":"001.2.3.004"})),
        (b"ip 256.2.3.4!", None),
        (b"char abc;", ("CHAR", {"value":"abc"})),
        (b"char ;", None), (b"char abc", None),
        (b"rest abc xyz", ("REST", {"tail":"abc xyz"})),
        (b"space\t \rend", ("SPACE", {"ws":"\t \r"})),
        (b"login alice port=-42", None), (b"val 12", None),
        (b"unknown", None),
    )


class ProceduralTests(unittest.TestCase):
    def test_primitives(self):
        for kind, arg, subject, expected in primitive_cases():
            with self.subTest(kind=kind, subject=subject):
                m = Motif(kind, arg)
                self.assertEqual(endpoint(m, subject, 0, Work()), expected)
                shifted = None if expected is None else expected + 1
                self.assertEqual(endpoint(m, b"x"+subject, 1, Work()), shifted)

    def test_golden_and_compaction(self):
        rules = basic_rules()
        for compact in (False, True):
            for source in (rules, dict(reversed(tuple(rules.items())))):
                graph = ProceduralPDAG(source, compact=compact)
                for subject, expected in basic_cases():
                    with self.subTest(compact=compact, subject=subject):
                        self.assertEqual(graph.run(subject), expected)
        self.assertLess(ProceduralPDAG(rules).nodes, ProceduralPDAG(rules, compact=False).nodes)

    def test_local_precedence_and_no_regex_backtracking(self):
        graph = ProceduralPDAG({"A": (field("word", "w"),),
                                "Z": (field("number", "n"),)})
        self.assertEqual(graph.run(b"12"), ("Z", {"n":"12"}))
        # liblognorm number consumes both digits, not regex [0-9]+2.
        self.assertIsNone(ProceduralPDAG({"R": (field("number","n"), lit("2"))}).run(b"12"))
        self.assertEqual(ProceduralPDAG({"A": (), "B": (field("rest","x"),)}).run(b""),
                         ("B", {"x":""}))  # project child-first identity policy

    def test_component_commitment_and_namespace(self):
        pair = {"P": (field("number","x"), lit(":"), field("number","y"))}
        component = Motif("component", b"pair", ("left",))
        right = Motif("component", b"pair", ("right",))
        paths = {"R": (component, lit(" "), right)}
        graph = ProceduralPDAG(paths, {"pair":pair})
        self.assertEqual(graph.run(b"1:2 3:4"), ("R", {"left":{"x":"1","y":"2"},
                                                       "right":{"x":"3","y":"4"}}))
        self.assertIsNone(graph.run(b"1:2 3:x"))
        prefix = {"short": (lit("a"),), "long": (lit("ab"),)}
        graph = ProceduralPDAG({"R": (Motif("component", b"p"), lit("b"))}, {"p":prefix})
        # The chosen longer component result is committed; no retry of
        # its shorter alternative when the outer continuation fails.
        self.assertIsNone(graph.run(b"ab"))
        self.assertEqual(graph.run(b"abb"), ("R", {}))
        nested = ProceduralPDAG({"R": (Motif("component", b"outer", ("a",)),)},
                                {"outer":{"O":(Motif("component", b"pair", ("b",)),)},
                                 "pair":pair})
        self.assertEqual(nested.run(b"1:2"), ("R", {"a":{"b":{"x":"1","y":"2"}}}))

    def test_reject_invalid_components(self):
        with self.assertRaises(ValueError):
            ProceduralPDAG({"R": (Motif("component", b"missing"),)})
        with self.assertRaises(ValueError):
            ProceduralPDAG({"R": ()}, {"p":{"P":(Motif("component", b"p"),)}})

    def test_limits_and_recovery(self):
        graph = ProceduralPDAG({"R":(field("number","x"),)})
        with self.assertRaises(NormalizationResourceError):
            graph.run(b"123", Work(max_checks=2))
        with self.assertRaises(NormalizationResourceError):
            graph.run(b"123", Work(max_calls=0))
        self.assertEqual(graph.run(b"123"), ("R", {"x":"123"}))
        with self.assertRaises(ValueError):
            graph.run("é".encode())

    def test_no_capture_leak_and_conflict(self):
        rules = {"A":(field("number","x"), lit(" "), field("number","x")),
                 "B":(field("word","w"), lit(" "), field("word","y"))}
        graph = ProceduralPDAG(rules)
        self.assertEqual(graph.run(b"12 12"), ("A", {"x":"12"}))
        self.assertEqual(graph.run(b"12 13"), ("B", {"w":"12","y":"13"}))


def emit(kind, payload):
    print("PIR_" + kind + " " + json.dumps(payload, sort_keys=True), flush=True)


def scale():
    for count in (1, 8, 32, 128, 512, 1024):
        for prefix_len in (0, 12, 24):
            prefix = "p"*prefix_len
            rules = {f"R{i:04d}": (lit(prefix+f"{i:04d}"+"q"*(24-prefix_len)+" "),
                                   field("number", "n")) for i in range(count)}
            subjects = [(prefix+f"{i:04d}"+"q"*(24-prefix_len)+" 42").encode()
                        for i in sorted({0, count//2, count-1})]
            subjects += [(prefix+"9999"+"q"*(24-prefix_len)+" 42").encode(),
                         (prefix+f"{count-1:04d}"+"q"*(24-prefix_len)+" BAD").encode()]
            graph, compact = ProceduralPDAG(rules, compact=False), ProceduralPDAG(rules)
            runs = {"sequential": lambda s,w: independent(rules,s,w),
                    "trie": graph.run, "compact": compact.run}
            totals = {}
            for name, run in runs.items():
                work = Work()
                observed = [run(s, work) for s in subjects]
                expected = [independent(rules,s,Work()) for s in subjects]
                if observed != expected:
                    raise AssertionError((name, count, prefix_len, observed, expected))
                totals[name] = {"calls":work.calls, "checks":work.checks,
                                "candidates":work.candidates, "backtracks":work.backtracks}
            samples = {name: [] for name in runs}
            for round_ in range(7):
                order = list(runs)
                order = order[round_%len(order):] + order[:round_%len(order)]
                for name in order:
                    start = perf_counter_ns()
                    for _ in range(3):
                        for subject in subjects:
                            runs[name](subject, Work())
                    samples[name].append((perf_counter_ns()-start)/1000/(3*len(subjects)))
            emit("SCALE", {"rules":count, "prefix":prefix_len, "subjects":len(subjects),
                           "nodes": [graph.nodes, compact.nodes],
                           "work":totals, "median_us":{n:median(v) for n,v in samples.items()}})
    pair = (field("number","x"), lit(":"), field("number","y"))
    for count in (1, 8, 32, 128):
        rules = {f"R{i:04d}": (lit(f"{i:04d} "), Motif("component", b"pair"))
                 for i in range(count)}
        expanded = {n: (path[0],)+pair for n,path in rules.items()}
        shared = ProceduralPDAG(rules, {"pair":{"P":pair}})
        flat = ProceduralPDAG(expanded)
        subject = f"{count-1:04d} 12:34".encode()
        a,b = Work(),Work()
        assert shared.run(subject,a) == flat.run(subject,b)
        emit("COMPONENT", {"rules":count, "shared_nodes":shared.nodes, "expanded_nodes":flat.nodes,
                            "shared_calls":a.calls,"expanded_calls":b.calls})


def differential():
    # Use released Ubuntu liblognorm, not the pinned source build. Record
    # version and exact outcomes; only compare common string-field scope.
    version = subprocess.check_output(["dpkg-query", "-W", "-f=${Package} ${Version}\n", "liblognorm-utils", "liblognorm5"], text=True).strip()
    lines = ["version=2"]
    for path in basic_rules().values():
        parts = []
        for m in path:
            if m.kind == "literal":
                parts.append(m.arg.decode("ascii"))
            else:
                extra = ":"+m.arg.decode("ascii") if m.arg else ""
                parts.append("%"+m.field[0]+":"+m.kind+extra+"%")
        lines.append("rule=:"+"".join(parts))
    subjects = [s for s,_ in basic_cases()]
    # CLI reads line records; CR may be stripped by transport, so use a
    # separate tab/space-only fixture for whitespace.
    subjects = [s for s in subjects if b"\r" not in s] + [b"space\t end"]
    with TemporaryDirectory() as tmp:
        path = Path(tmp)/"pilot.rulebase"
        path.write_text("\n".join(lines)+"\n", encoding="ascii")
        proc = subprocess.run(["lognormalizer","-r",str(path),"-e","json"],
                              input=b"\n".join(subjects)+b"\n", capture_output=True, check=True)
    records = [json.loads(line) for line in proc.stdout.splitlines()]
    if len(records) != len(subjects):
        raise AssertionError((proc.stdout, proc.stderr))
    graph = ProceduralPDAG(basic_rules())
    rows = []
    for subject, record in zip(subjects, records):
        actual = None if "unparsed-data" in record else record
        result = graph.run(subject)
        expected = result[1] if result is not None else None
        rows.append({"subject":subject.decode("ascii"), "liblognorm":actual, "procedural":expected,
                     "equal":actual == expected})
    emit("LIBLOGNORM", {"version":version, "rows":rows})
    if not all(row["equal"] for row in rows):
        raise AssertionError("Procedural differential mismatch")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--liblognorm", action="store_true")
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(ProceduralTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    if args.liblognorm:
        differential()
    else:
        scale()
