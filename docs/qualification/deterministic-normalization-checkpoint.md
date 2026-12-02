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

## Pending gates

1. Broaden and evaluate conservative inclusion recognition on actual Grok patterns; qualify union and bounded regular fragments, compare with the original JIT metrics, and report unknown and reversed policy orders separately.
2. Establish continuation-aware compiler boundaries. Investigate callback-assisted backtracking versus composite transitions with attention to callback overhead, control verbs, capture context and resource limits.
3. Translate native ECS capture names, nested Grok references, optional groups, alternation and conversions without changing matching semantics.
4. Integrate finalized PDAG and priority registry with GrokLogNorm. Preserve existing loader and sample corpus. Replace the old graph runtime only after equivalence and correctness tests pass.
5. Qualify actual Gerhards examples and Zeek normalization, resource limits, cross-platform result stability and performance. Remove NetworkX only after its remaining loader role is addressed.
6. Complete research reports, remaining ADRs and technical article; integrate after qualification.

The legacy GrokLogNorm runtime remains unqualified. The green component-level suite is not a claim that the full normalization programme is complete.
