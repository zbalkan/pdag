# Continuation matcher qualification (M16–M19)

Status: interpreted binding experiment passed; production integration and resource qualification pending.

## Evidence

- Baseline: `65049113f46502a38cdda93c8e836395580a56da`.
- Test-only commit: [ae2427f91868b504ea8ec230fdf37f319da6752b](https://github.com/zbalkan/pdag/commit/ae2427f91868b504ea8ec230fdf37f319da6752b).
- [CI run 47218842836](https://github.com/zbalkan/pdag/actions/runs/47218842836): Ubuntu, Windows and macOS passed, 79 tests each (seven new test methods). All used pcre2 0.7.1 / native PCRE2 10.47, interpreted mode for this experiment.
- Linux corpus qualification reproduced 191 compiled complex definitions, no rejected definitions, 521 vertices, 520 edges, seven branching vertices, one changed adjacency, five supported and 192 unsupported grammar-build attempts, two DISJOINT proof calls. This reproduces the previous topology and proof counts, not a new motif graph. Median construction times were 67.13 ms canonical and 89.65 ms inclusion, with 788209 and 981113 peak traced Python bytes respectively.

## Contract and experimental scope

The test harness uses a compiled PCRE2 expression with an appended terminal callout, NOOPT, anchored matching on the original subject and invocation-local callback dispatch using ContextVar. A candidate is copied from the callout before its continuation runs. Failure resumes native backtracking; acceptance terminates matching. Callback exceptions are captured, ABORT is returned, and the original exception is propagated after the native invocation returns. No public normalization code changed.

Candidate ordering, empty captures, same-endpoint alternatives, contextual assertions, Unicode character offsets, conversion rejection, candidate-first rule selection, same-pattern reentry, concurrency and explicit abort propagation passed. The same-pattern depth test traversed 16 nested calls; a configured depth limit of 16 rejected a 17th call and state was restored. The harness default of 32 is experimental, not a qualified production limit.

## Measurements

Median microseconds per operation at 129 root candidates, five interleaved timing samples. Compilation excluded. Times are diagnostic only. Work-count and result assertions are mandatory. All three strategies used identical patterns and continuations. Compare within a runner, not between runners.

| Runner | Workload | Eager | Replay | Continuation |
|---|---|---:|---:|---:|
| Linux | early | 552.1 | 20.3 | 18.3 |
| Linux | late | 952.2 | 20508.6 | 1033.5 |
| Linux | fail | 951.7 | 20769.5 | 1018.3 |
| Windows | early | 301.1 | 9.5 | 9.4 |
| Windows | late | 523.8 | 11803.4 | 525.8 |
| Windows | fail | 541.3 | 12189.9 | 524.9 |
| macOS | early | 584.8 | 23.7 | 9.9 |
| macOS | late | 961.3 | 19716.6 | 1145.6 |
| macOS | fail | 760.8 | 15239.1 | 721.8 |

For late success, total matching calls were 130 eager, 258 replay and 130 continuation. Total candidate events were 130, 8386 and 130 respectively, including one successful suffix event. For complete failure replay additionally revisits all 129 root candidates to establish exhaustion. Continuation retains native backtracking state without buffering all alternatives. It is the preferred implementation candidate, not yet a qualified production runtime.

## Remaining constraints

The [pinned Python implementation](https://github.com/grtetrault/pcre2.py/blob/v0.7.1/src/pcre2/__init__.py) allocates an invocation-specific match context when a callback is present. The [Cython implementation](https://github.com/grtetrault/pcre2.py/blob/v0.7.1/src/pcre2/_cy.pyx) allocates match data per call, copies callout offsets, and does not expose separate JIT-stack assignment through the public API. The earlier native JIT experiment used independent stacks. Do not infer nested JIT safety from it. Interpreted matching is the qualified experimental path; nested JIT remains unqualified. The binding does not expose explicit native match/depth limits through its public interface. Candidate and continuation budgets do not bound work before the next callout. Native resource failures and an overall search budget still require qualification.

The binding's string-offset conversions scan UTF-8 prefixes (idx_char_to_byte and idx_byte_to_char). Repeated invocations at increasing offsets can accumulate quadratic prefix scanning on long inputs with many transitions. This is a source-derived risk, not a measured bottleneck. Measure before considering changes to representation or binding.

M19: native PCRE2 10.46 constituent probes on a timestamp and tab-separated session ID found one candidate for the existing atomic NUMBER expression; NOTSPACE alone yielded four endpoints for C123, while the expression (\\S+)\\t yielded one candidate preserving C123. These are witnesses, not a general decomposition proof. Equal endpoints alone do not justify eliminating callbacks because captures can differ. A fast path must establish equivalent continuation-relevant candidate outcomes, preserve context and extraction, and respect A09. Do not generate composites merely to eliminate callbacks.

## Gate status

M16: interpreted binding comparison passed. M17: interpreted reentry and concurrency passed for tested cases across three platforms. M18: partial, explicit application budgets tested; production depth and native work limits outstanding. M19: preliminary native witnesses and source analysis; no optimization implemented. M20: full Zeek pilot not executed. R00.3 baseline reproduced; R00.6 independent motif interpreter and R01 registry implementation remain outstanding.

No dependency changes, new branch, issue, pull request or merge. No architectural decision superseded. The accepted A01–A09 contract remains binding.
