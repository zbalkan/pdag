"""Pinned Sagan fixture and native-v2 differential; research only.

Preserve rule bytes, prefix state and tag metadata. Test each source rule
in isolation before interpreting any combined results. Unsupported pilot
syntax, native loader diagnostics and semantic disagreements are evidence,
not automatic permanent exclusions.
"""
from dataclasses import dataclass
from hashlib import sha1
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from procedural_pdag import Motif, ProceduralPDAG, Work, lit
from search_budget import NormalizationResourceError

ROOT = Path(__file__).resolve().parent / "fixtures" / "sagan"
SOURCE = ROOT / "normalization.rulebase"
MANIFEST = ROOT / "manifest.json"
SIMPLE = {"word", "number", "ipv4", "rest", "whitespace", "char-to",
          "char-sep", "string-to", "alpha", "quoted-string", "date-iso",
          "time-24hr", "mac48"}


@dataclass(frozen=True)
class Rule:
    line: int
    prefix: str
    source: str

    @property
    def body(self):
        return self.prefix + self.source.partition(":")[2]

    @property
    def tags(self):
        return self.source.partition(":")[0][5:]

    def isolated(self):
        return "version=2\nprefix=" + self.prefix + "\n" + self.source + "\n"


class UnsupportedPilot(ValueError):
    pass


def fixture():
    raw = SOURCE.read_bytes()
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    digest = sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    if digest != manifest["git_blob_sha1"]:
        raise AssertionError("Sagan source blob changed")
    lines = raw.decode("ascii").split("\n")
    if lines[0] != "version=2" or manifest["grammar_version"] != 2:
        raise AssertionError("Unexpected rulebase grammar")
    prefix = ""
    rules = {}
    subjects = set()
    for n, line in enumerate(lines[1:], 2):
        if line.startswith("prefix="):
            prefix = line[7:]
        elif line.startswith("rule="):
            if ":" not in line:
                raise AssertionError(("Missing rule separator", n))
            rules[n] = Rule(n, prefix, line)
        elif line.startswith("#"):
            # These are candidate inputs, not labelled examples. Keep
            # original spacing and also try removal of one comment space.
            candidate = line[1:]
            if n > 32 and candidate.strip() and not candidate.lstrip().startswith(
                    ("#", "*", "rule=", "prefix=", "include=")):
                subjects.add(candidate)
                if candidate.startswith(" "):
                    subjects.add(candidate[1:])
        elif line.strip():
            raise AssertionError(("Unrecognised source directive", n))
    if len(rules) != manifest["active_rules"]:
        raise AssertionError("Unexpected rule count")
    for line, reason in manifest["exclusions"].items():
        if str(int(line)) != line or int(line) not in rules or not isinstance(reason, str) or not reason.strip():
            raise AssertionError(("Invalid explicit exclusion", line, reason))
    return manifest, rules, tuple(sorted(subjects))


def lower(rule):
    """Source-derived classical single-endpoint primitives.

    Tags are metadata and compared separately, not extraction fields.
    New parser candidates require the live v2.0.9 differential.
    Decline unqualified escaping and duplicate fields.
    """
    s = rule.body
    parts = []
    literal = []
    names = set()
    i = 0

    def flush():
        if literal:
            parts.append(lit("".join(literal)))
            literal.clear()

    while i < len(s):
        if s[i] == "\\":
            raise UnsupportedPilot("literal escape")
        if s[i] != "%":
            literal.append(s[i])
            i += 1
            continue
        if s.startswith("%%", i):
            literal.append("%")
            i += 2
            continue
        flush()
        end = s.find("%", i + 1)
        if end < 0:
            raise UnsupportedPilot("unclosed field")
        fields = s[i+1:end].split(":", 2)
        if len(fields) < 2:
            raise UnsupportedPilot("invalid field")
        name, kind = fields[:2]
        if kind not in SIMPLE:
            raise UnsupportedPilot("parser: " + kind)
        if not name or (name != "-" and name in names):
            raise UnsupportedPilot("empty or duplicate field")
        if name != "-":
            names.add(name)
        arg = b""
        if kind in ("char-to", "char-sep", "string-to"):
            p = fields[2] if len(fields) == 3 else ""
            if len(p) == 4 and p.startswith(r"\x"):
                try:
                    arg = bytes((int(p[2:], 16),))
                except ValueError as exc:
                    raise UnsupportedPilot(kind + " parameter") from exc
            elif p and "\\" not in p:
                arg = p.encode("ascii")
            else:
                raise UnsupportedPilot(kind + " parameter")
            if not arg.isascii() or b"\0" in arg or b"\n" in arg or b"\r" in arg:
                raise UnsupportedPilot("non-ASCII or control delimiter")
            if kind in ("char-to", "char-sep") and len(arg) != 1:
                raise UnsupportedPilot(kind + " multi-byte delimiter")
            if kind == "string-to" and len(arg) < 2:
                raise UnsupportedPilot("string-to single-byte delimiter")
        elif len(fields) != 2:
            raise UnsupportedPilot("unexpected parser parameter")
        parts.append(Motif(kind, arg, () if name == "-" else (name,)))
        i = end + 1
    flush()
    return tuple(parts)


def witness(path):
    examples = {"number": b"42", "word": b"alice", "ipv4": b"192.0.2.1",
                "rest": b"example tail", "whitespace": b" ", "alpha": b"Alice",
                "quoted-string": b'"alice"', "date-iso": b"2025-01-31",
                "time-24hr": b"12:34:56", "mac48": b"00:11:22:33:44:55",
                "string-to": b"example "}
    return b"".join(m.arg if m.kind == "literal" else
                    next(bytes((c,)) for c in b"abc" if c not in m.arg)
                    if m.kind in ("char-to", "char-sep") else examples[m.kind]
                    for m in path).decode("ascii")


def verify_packages(manifest):
    expected = manifest["reference"]["packages"]
    output = subprocess.check_output(
        ["dpkg-query", "-W", "-f=${Package} ${Version}\n", *expected],
        text=True)
    actual = dict(line.split(" ", 1) for line in output.splitlines())
    if actual != expected:
        raise AssertionError(("liblognorm package drift", actual, expected))
    return actual


def native(path, subjects):
    proc = subprocess.run(["lognormalizer", "-r", str(path), "-e", "json", "-T"],
                          input=("".join(s + "\n" for s in subjects)).encode("ascii"),
                          capture_output=True, timeout=30)
    diagnostics = proc.stderr.decode("utf-8", errors="replace")
    if proc.returncode < 0:
        raise RuntimeError(("native process terminated", proc.returncode, diagnostics))
    records = [json.loads(row) for row in proc.stdout.splitlines()]
    complete = len(records) == len(subjects) and all(isinstance(r, dict) for r in records)
    if not complete and not (proc.returncode or diagnostics.strip()):
        raise AssertionError(("Native output cardinality/type", len(records), len(subjects)))
    # Loader errors can coexist with usable output from other rules.
    # Preserve complete diagnostic-bearing results, but never classify
    # them as clean qualification or promote them to goldens.
    return {"returncode": proc.returncode, "diagnostics": diagnostics,
            "records": [None if "unparsed-data" in r else r for r in records]
                       if complete else None}


def audit(output):
    manifest, rules, comments = fixture()
    version = verify_packages(manifest)
    golden = {}
    for case in manifest["golden"]:
        golden.setdefault(case["line"], []).append(case)
    explicit = manifest["exclusions"]
    rows = []
    golden_failures = []
    supported = {}
    positive = set()
    inputs = set(comments)
    for cases in golden.values():
        inputs.update(c["subject"] for c in cases)
    # First classify the pilot subset and generate witnesses independently
    # of the native results. No production parser is changed.
    for n, rule in rules.items():
        try:
            path = lower(rule)
        except UnsupportedPilot as exc:
            supported[n] = str(exc)
        else:
            supported[n] = path
            inputs.add(witness(path))
    inputs = sorted(inputs)
    with TemporaryDirectory() as tmp:
        base = Path(tmp) / "isolated.rulebase"
        for n, rule in rules.items():
            base.write_bytes(rule.isolated().encode("ascii"))
            result = native(base, inputs)
            records = result.pop("records")
            row = {"line": n, "tags": rule.tags, "explicit_exclusion": explicit.get(str(n)),
                   **result, "native_matches": [], "pilot_status": "not_compared"}
            rows.append(row)
            if records is not None:
                row["native_matches"] = [{"subject": s, "record": r}
                                         for s,r in zip(inputs, records) if r is not None]
            if records is None or result["returncode"] or result["diagnostics"].strip():
                row["pilot_status"] = "native_diagnostic"
                if n in golden:
                    golden_failures.append({"line": n, "reason": "native diagnostic", **result})
                continue
            if row["native_matches"]:
                positive.add(n)
            for case in golden.get(n, []):
                if records[inputs.index(case["subject"])] != case["record"]:
                    golden_failures.append({"reason": "native disagreement", "case": case,
                                            "actual": records[inputs.index(case["subject"])]})
            if str(n) in explicit:
                row["pilot_status"] = "explicit_exclusion"
                continue
            path = supported[n]
            if isinstance(path, str):
                row.update(pilot_status="unsupported", reason=path)
                continue
            graph = ProceduralPDAG({str(n): path})
            mismatches = []
            resources = []
            agreements = 0
            for subject, expected in zip(inputs, records):
                try:
                    value = graph.run(subject.encode("ascii"), Work())
                except NormalizationResourceError:
                    resources.append(subject)
                    continue
                actual = None if value is None else value[1]
                if actual is not None and rule.tags:
                    actual = {**actual, "event.tags": rule.tags.split(",")}
                if actual != expected:
                    mismatches.append({"subject": subject, "native": expected, "pilot": actual})
                elif actual is not None:
                    agreements += 1
            row.update(pilot_status="compared", comparisons=len(inputs)-len(resources),
                       positive_agreements=agreements, mismatches=mismatches, resource_limited=resources)
            for case in golden.get(n, []):
                value = graph.run(case["subject"].encode("ascii"))
                if (None if value is None else value[1]) != case["record"]:
                    golden_failures.append({"reason": "pilot disagreement", "case": case})
        # The untouched original is probed separately, even if individual
        # rules have diagnostics. Do not infer rule selection from isolation.
        combined = native(SOURCE, inputs)
        records = combined.pop("records")
        if records is not None:
            combined["matches"] = [{"subject": s, "record": r} for s,r in zip(inputs, records) if r is not None]
            combined["rejections"] = sum(r is None for r in records)

        # Apply only reviewable manifest exclusions to a separate copy.
        # Excluded rules are still audited individually above.
        if explicit:
            filtered = Path(tmp) / "reviewed.rulebase"
            lines = SOURCE.read_bytes().split(b"\n")
            for line in explicit:
                i = int(line)-1
                lines[i] = b"# excluded from qualification: " + lines[i]
            filtered.write_bytes(b"\n".join(lines))
            reviewed = native(filtered, inputs)
            reviewed_records = reviewed.pop("records")
            if reviewed_records is not None:
                reviewed["matches"] = [{"subject": s, "record": r} for s,r in zip(inputs, reviewed_records) if r is not None]
                reviewed["rejections"] = sum(r is None for r in reviewed_records)
        else:
            reviewed = None

    summary = {"version": version, "source_blob": manifest["git_blob_sha1"],
               "rules": len(rules), "subjects": len(inputs),
               "native_clean_rules": sum(r["pilot_status"] != "native_diagnostic" for r in rows),
               "native_diagnostic_lines": [r["line"] for r in rows if r["pilot_status"] == "native_diagnostic"],
               "native_positive_rules": len(positive),
               "pilot_compared_rules": sum(r["pilot_status"] == "compared" for r in rows),
               "pilot_positive_clean_rules": sum(r.get("positive_agreements",0)>0 and not r["mismatches"] and not r["resource_limited"] for r in rows if r["pilot_status"] == "compared"),
               "pilot_discrepant_lines": [r["line"] for r in rows if r.get("mismatches")],
               "explicit_exclusions": explicit,
               "original_combined_diagnostic": combined["diagnostics"],
               "golden_cases": len(manifest["golden"]),
               "golden_failures": golden_failures,
               "pilot_unsupported": {str(r["line"]): r["reason"] for r in rows if r["pilot_status"] == "unsupported"},
               "pilot_resource_lines": [r["line"] for r in rows if r.get("resource_limited")]}
    Path(output).write_text(json.dumps({"summary": summary, "rules": rows,
                                       "original_combined": combined, "reviewed_combined": reviewed,
                                       "subjects": inputs}, indent=2, sort_keys=True)+"\n", encoding="utf-8")
    print("SAGAN_QUALIFICATION " + json.dumps(summary, sort_keys=True), flush=True)
    if golden_failures:
        raise AssertionError(("Golden Sagan cases failed; see report", len(golden_failures)))


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    audit(parser.parse_args().output)
