"""Independent pinned Grok raw-span oracle for R03 recovered cases.

One subject per request isolates errors. Native exhaustion/errors remain
inconclusive. A typed rejection is not automatically a syntactic rejection.
Compare the first raw full-match span vector before conversion.
"""
import json
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

import pir_ir
from pir_inventory import load, inventory
from pir_ir import Lowerer
from pir_ir_differential import spans
from pir_native_corpus import RUBY, CONFIG, IMAGE
from pir_sequence_experiment import failed_sequence
from search_budget import NormalizationResourceError
from test_production_family import family_cases

ROOT = Path(__file__).resolve().parents[1]


def requests_for_cases(definitions, rows, cases):
    requests, expected = [], {}
    for name, text in cases:
        deps = set()
        pending = list(rows[name]["references"])
        while pending:
            dep = pending.pop()
            if dep in deps:
                continue
            deps.add(dep)
            pending.extend(rows[dep]["references"])
        i = len(requests)
        requests.append({"probe_id": i, "name": name, "pattern": definitions[name],
                         "definitions": [[d, definitions[d]] for d in sorted(deps)],
                         "subjects": [text.decode("ascii")]})
        op = Lowerer(definitions).rule(name)
        with patch.object(pir_ir, "_candidates", failed_sequence):
            try:
                result = spans(op, text)
            except NormalizationResourceError as exc:
                expected[i] = {"status": "resource", "error": str(exc)}
            else:
                expected[i] = {"status": "rejected" if result is None else "accepted",
                               "spans": result}
    return requests, expected


def compare_events(requests, expected, stdout):
    seen, report = set(), []
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict) or "probe_id" not in event:
            continue
        i = event["probe_id"]
        if type(i) is not int or not 0 <= i < len(requests) or i in seen:
            raise AssertionError(("unexpected event", event))
        seen.add(i)
        if event.get("gem") != "0.11.5" or event.get("jruby") != "10.0.5.0":
            raise AssertionError(("runtime pin", event))
        if "native_error" in event:
            native = {"status": "error", "error": event["native_error"]}
        else:
            if event.get("native_compiled") is not True or len(event["results"]) != 1:
                raise AssertionError(("invalid oracle result", event))
            result = event["results"][0]
            native = {"status": "rejected" if result is None else "accepted",
                      "spans": result}
        procedural = expected[i]
        comparable = native["status"] != "error" and procedural["status"] != "resource"
        agreement = native == procedural if comparable else None
        report.append({"probe_id": i, "rule": requests[i]["name"],
                       "subject_hex": requests[i]["subjects"][0].encode("ascii").hex(),
                       "native": native, "procedural": procedural, "agreement": agreement})
    if len(seen) != len(requests):
        raise AssertionError(("missing oracle events", len(seen), len(requests)))
    return sorted(report, key=lambda row: row["probe_id"])


def main():
    definitions, _ = load(ROOT/"patterns")
    rows = inventory(ROOT/"patterns")["rows"]
    fixture = json.loads((ROOT/"tests/fixtures/pir_resource_cases.json").read_text())
    cases = [(c["rule"], bytes.fromhex(c["subject_hex"])) for c in fixture["synthetic_cases"]]
    family = family_cases()[45]
    if family[:2] != ("BRO_HTTP", "synthetic-http"):
        raise AssertionError("Family fixture identity changed")
    cases.append(("ZEEK_HTTP", family[2].encode("ascii")))
    requests, expected = requests_for_cases(definitions, rows, cases)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        root.chmod(0o755)
        (root/"audit.rb").write_text(RUBY, encoding="utf-8")
        (root/"audit.conf").write_text(CONFIG, encoding="utf-8")
        proc = subprocess.run(["docker", "run", "--rm", "-i", "-e",
                               "LS_JAVA_OPTS=-Xms512m -Xmx512m",
                               "-v", f"{root}:/pir:ro", IMAGE,
                               "-f", "/pir/audit.conf", "--pipeline.workers", "1",
                               "--log.level", "error"],
                              input="".join(json.dumps(x)+"\n" for x in requests),
                              text=True, encoding="utf-8", capture_output=True, timeout=300)
    if proc.returncode:
        raise RuntimeError((proc.returncode, proc.stderr[-6000:]))
    report = compare_events(requests, expected, proc.stdout)
    print("PIR_RESOURCE_ORACLE "+json.dumps(report, sort_keys=True), flush=True)
    if any(row["agreement"] is False for row in report):
        raise AssertionError("Recovered resource case differs from pinned Grok")


if __name__ == "__main__":
    main()
