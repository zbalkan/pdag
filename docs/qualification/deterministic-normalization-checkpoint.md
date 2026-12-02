# Qualification checkpoint: deterministic normalization

Development branch: feat/deterministic-normalization. Baseline main f6c34b0910a6a34aff9c2104f1e5f62263994418; experimental reference 8cf260a013c7442fb0fe932bd062beec31e1bcb2.

## Evidence

- Baseline Python 3.13, pcre2 0.7.1, networkx 3.5: run 46985980291, all three OS jobs passed.
- Base registry resolution and priority: run 46986312464, passed.
- Greedy/lazy catch-all equivalence: run 46986521826, passed.
- Independent immutable graph and transactional traversal: run 46986625883, passed.
- Full-library qualification initially failed on RCONTROLLER, a native ECS named capture incorrectly classified as base. Corrected classifier and retained regression: run 46987197613, 31 tests passed per OS.
- PCRE2 callouts with and without JIT: run 46987567783, 34 tests passed per OS (102 executions). Tested greedy/lazy endpoint sequences, conversion-driven alternative capture assignments and Unicode offsets with lookbehind. Tests use NOOPT.
- Core reference definitions are the existing patterns/grok-patterns blob 119f5bd400aaf5f955467d61978a4e3830c1e78e, identical to the inspected ECS upstream blob. Existing patterns/zeek provides real Zeek motifs. Witness checks demonstrate distinctions, not universal inclusion.

Workflow results: https://github.com/zbalkan/pdag/actions

## Priority algorithm comparison

The full registry contains 171 base patterns. The ten reference precedence relationships were checked on actual expanded Grok definitions:

| Candidate | Automatic strict proofs | Structural inclusion | Correct | Reversed |
| --- | ---: | ---: | ---: | ---: |
| Initial structural recognizer, run 46987925388 | 0 | 0 | 3 | 7 |
| Bounded regular comparison, runs 46988515367 / 46988575949 | 8 | 0 | 8 | 2 |
| Bitset NFA and isolated-union constraints, run 46989046526 | 8 | 2 | 10 | 0 |

The two structural relationships are IPV4 ⊆ IP and IPV6 ⊆ IP; the independent PCRE2 witness tests establish strictness for these actual definitions. The general compare API continues to return UNKNOWN for their exact relationship. The restricted proof engine does not claim general PCRE2 language containment.

The latest recorded component suite passed 42 tests on Linux, Windows and macOS. The Linux suite duration changed from 33.123 s (unoptimized bounded analysis) to 6.106 s (bitset exploration and transition caching). macOS and Windows suite durations were 3.831 s and 5.619 s. These are CI suite durations, not isolated or controlled initialization benchmarks.

## Pending gates

1. Extend reference coverage beyond the initial ten pairs; compare with the original JIT metrics and measure isolated initialization time, memory, unknown relationships and proof-budget exhaustion. Confirm soundness of the restricted proof fragment and structural union recognition before production integration.
2. Establish continuation-aware compiler boundaries. Investigate callback-assisted backtracking versus composite transitions with attention to callback overhead, control verbs, capture context and resource limits.
3. Translate native ECS capture names, nested Grok references, optional groups, alternation and conversions without changing matching semantics.
4. Integrate finalized PDAG and priority registry with GrokLogNorm. Preserve existing loader and sample corpus. Replace the old graph runtime only after equivalence and correctness tests pass.
5. Qualify actual Gerhards examples and Zeek normalization, resource limits, cross-platform result stability and performance. Remove NetworkX only after its remaining loader role is addressed.
6. Complete research reports, remaining ADRs and technical article; integrate after qualification.

The legacy GrokLogNorm runtime remains unqualified. The green component-level suite is not a claim that the full normalization programme is complete.
