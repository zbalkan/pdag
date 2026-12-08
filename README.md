# PDAG — Grok log normalization

PDAG is a Python log normalization engine inspired by liblognorm v2. It extracts
typed records through a shared, immutable parse graph with deterministic local
motif precedence and native PCRE2 continuations. It does not globally rank whole
rules by first-match order.

The [architectural fidelity record](docs/adr/0003-pdag-architectural-fidelity.md)
separates the classical liblognorm reference, current production contract,
and approved replacement research direction. Experimental implementations
are not the public runtime.

## Requirements

Python 3.13 (qualified on Linux, Windows and macOS) and the pinned dependency
in `requirements.txt`. NetworkX is not required.

```sh
python -m pip install -r requirements.txt
python -m pip check
```

## Python interface

Run from the repository with `src` on the Python import path (for example,
run the following from the `src` directory):

```python
from grok_lognorm import GrokLogNorm

engine = GrokLogNorm(
    "../patterns",
    entrypoints=("BIND9_QUERYLOG", "HTTPD_COMMONLOG", "SYSLOGLINE"),
)
record = engine.normalize("Dec  6 10:00:00 host sshd[42]: login accepted")
# {'timestamp': 'Dec  6 10:00:00', 'host': {'hostname': 'host'},
#  'process': {'name': 'sshd', 'pid': 42}, 'message': 'login accepted'}
```

Entrypoints must be explicitly selected. Other definitions remain reusable
motifs, even when they contain captures. Initialization is synchronous;
`InvalidRulebaseError` (from `motif_registry`) distinguishes invalid
configuration from an ordinary no-match. `normalize()` returns a typed
dictionary, including an empty dictionary for a successful empty record, or
`None` for ordinary rejection. `NormalizationResourceError` (from
`search_budget`) and engine errors propagate. Optional integer
`overrides` select among eligible precedence classes; they cannot reverse
proven strict language inclusion. Use `is_ready()` if retaining an existing
readiness check; successful construction implies readiness.

The supported syntax, extraction semantics and resource qualifications are
described in the [architecture contract](docs/adr/0001-deterministic-normalization.md).
The supplied patterns are not complete protocol validators.

## Demonstration

From the repository root, select the eligible format names explicitly:

```sh
python src/main.py ZEEK_CONN ZEEK_DNS
```

Use `--patterns` and `--samples` to select other directories. The demonstration
skips blank/comment lines and preserves the remaining subjects apart from line
endings. A successful empty record is printed as a success.

## Development

The [roadmap](ROADMAP.md) records the completed C00–C09 qualification and
its evidence. Run `python tests/qualify_performance.py` from the repository
root with `src` on the Python import path (the CI workflow sets this).
The whole-expression and historical graph controls are retained for correctness
and performance comparisons; the public runtime uses only the qualified motif
graph. The measured cohorts do not establish a general throughput advantage:
sequential whole-expression PCRE2 was faster on every comparable cohort.
The motif graph provides deterministic local precedence and extraction-valid
continuations, and failure reuse substantially reduces repeated failed-state
exploration in qualified stress workloads. Different winner policies and
resource outcomes must not be presented as interchangeable benchmarks.
