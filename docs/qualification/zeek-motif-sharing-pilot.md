# M20 — Complete Zeek motif-sharing pilot

## Scope and evidence

Status: two-rule pilot qualified; general decomposition, registry-derived precedence and production performance remain open.

- Implementation: [845db91a01617b9cd466dced63b10ab1d5ff09fe](https://github.com/zbalkan/pdag/commit/845db91a01617b9cd466dced63b10ab1d5ff09fe).
- [CI run 47219562085](https://github.com/zbalkan/pdag/actions/runs/47219562085): all three platform jobs passed; 80 tests per platform. Linux corpus qualification also passed.
- Binding: pinned pcre2 0.7.1, interpreted matching. No nested JIT.
- Explicit entrypoints: ZEEK_CONN and ZEEK_DNS. This is not qualification of all Zeek/Bro definitions.

The pilot retains seven common initial Grok references and seven literal tab edges, then a separate complete suffix per rule. It fails closed if the expected top-level prefix structure changes. This scope-specific decomposition is not a general compiler algorithm. Both graph variants use the same nine compiled matcher objects and candidate-first continuation mechanism. Adjacency is fixed during construction; canonical rule-name order is a control, not a new priority policy. Acceptance follows continuations, consistent with A08. Extraction is transactional.

The sequential reference uses CompleteRule with the existing whole-rule compiler's expanded source and capture metadata. Its extraction validation is independent of graph materialization, but expansion is shared. Thus the comparison qualifies decomposition/traversal relative to that expansion, not the Grok compiler itself. Each isolated motif path is compared with its whole-rule result, and each combined graph result is checked against the set of extraction-valid rules. Timing cohorts exclude ambiguous matches.

## Correctness and topology

44 cases on each platform: 24 repository samples (first 12 non-comment records of each file) and 20 modifications (Unicode session ID, IPv6 source, IPv6 zone on source or destination, malformed timestamp/port/destination, empty session, truncation and empty input). 32 matched, 12 did not, zero ambiguous. Every isolated path and selected graph result agreed with the applicable whole-rule record. JSON comparison distinguishes numeric types and absent versus empty fields. Maximum observed nested matcher depth was eight. The earlier resource-limit qualifications are unchanged.

| Metric | Independent paths | Shared graph |
|---|---:|---:|
| Vertices | 31 | 17 |
| Edges | 30 | 16 |
| Root outdegree | 2 | 1 |
| Distinct compiled motif/suffix matchers | 9 | 9 |

The graph is a prefix trie for this pilot. No reconvergence, priority inference, literal compaction, general decomposition or production runtime integration was implemented.

## Work counts

Identical across the three platforms. Each cohort contains 12 subjects. Whole-rule calls and motif calls represent different units of work; do not compare counts as equal-cost operations.

| Cohort | Whole-rule calls | Independent motif calls | Shared motif calls | Independent candidate events | Shared candidate events |
|---|---:|---:|---:|---:|---:|
| Connection samples | 12 | 96 | 96 | 96 | 96 |
| DNS samples | 24 | 324 | 108 | 660 | 96 |
| Invalid | 24 | 124 | 62 | 416 | 208 |

For DNS, sharing reduces matcher invocations by 66.7% and candidate events by 85.5%. Independent paths exhaust alternatives in the common prefix after the connection suffix fails, then restart the prefix for DNS. The shared path tries the DNS continuation before requesting another prefix candidate. This is the intended candidate-first structural benefit, not a benefit from fewer compiled expressions. On invalid inputs sharing halves motif work relative to independent paths. For the first successful rule no work-count reduction occurs.

## Latency

Median microseconds per record, five interleaved timing samples, three passes per cohort per sample; compilation excluded. These are CI microbenchmarks, not stable production throughput or cross-platform rankings. Raw samples and per-case counters are in the M20_ZEEK JSON lines of the CI job logs.

| Runner | Cohort | Sequential whole rule | Independent motifs | Shared motifs |
|---|---|---:|---:|---:|
| Linux | Connection | 63.9 | 87.0 | 90.0 |
| Linux | DNS | 86.9 | 351.3 | 92.7 |
| Linux | Invalid | 11.0 | 170.4 | 83.4 |
| Windows | Connection | 86.9 | 132.7 | 139.7 |
| Windows | DNS | 122.5 | 546.8 | 140.9 |
| Windows | Invalid | 19.2 | 246.9 | 125.2 |
| macOS | Connection | 85.7 | 116.4 | 213.9 |
| macOS | DNS | 177.0 | 682.4 | 135.3 |
| macOS | Invalid | 41.1 | 259.5 | 160.2 |

Shared motifs improve DNS latency relative to independent motifs by 3.79x, 3.88x and 5.04x respectively. Against sequential whole-rule execution, shared motifs are slower for connection and invalid cohorts on every platform; DNS is slower on Linux and Windows but faster in this macOS run. Equal work counts for the two graph models on connection records do not imply equal observed latency; the macOS difference in particular warrants repeated measurements. No general performance superiority claim is justified.

## Next controlled experiments

1. Measure copying only extraction-relevant capture groups instead of all groups in Probe. The current binding still copies native offset vectors; the experiment can isolate Python extraction overhead without changing dependencies or graph semantics.
2. Measure ordinary anchored matching for demonstrably continuation-independent outcomes, not a list of privileged names. Preserve zero-consumption, capture alternatives and native preference. Compare against the same graph with callouts.
3. Investigate failure cost by profiling the invalid cohort, separating regex work, callback/extraction, offset conversion and graph traversal. Do not infer bottlenecks from latency alone.
4. Expand the explicitly selected rule family and sample diversity, including ambiguity and more competing branches. Compare against sequential whole-rule PCRE2 and the literal-prefix baseline, with identical eligibility and a declared winner contract. Measure compilation and memory separately.

The accepted A01–A09 contract is unchanged. M20 is passed for the two-rule pilot only. M18 production resource bounds, M19 optimization qualification, general R01/R02 compilation and R03 registry-derived precedence remain open. No production code, dependencies, new branch, issue, pull request or merge.
