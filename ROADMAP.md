# PDAG — Roadmap and qualification

As of 2026-12-05. Authoritative development branch: `feat/deterministic-normalization`.
Design contract: [Architecture and decisions](docs/adr/0001-deterministic-normalization.md).

## Current checkpoint

Latest qualified baseline: [0119c1d](https://github.com/zbalkan/pdag/commit/0119c1ddb9d8746d5284296bf6985ac5b8f9fc6b), [CI 47572399261](https://github.com/zbalkan/pdag/actions/runs/47572399261), 135 tests per OS (405 executions). C00–C04 qualified; C05 production family, corpus inventory, V02 lexical correction and V03 structural depth correction passed; remaining algorithmic corrections open; public runtime remains unqualified.

| Component | State |
|---|---|
| Public GrokLogNorm | Legacy NetworkX runtime; unqualified |
| Whole-rule reference and Grok compiler | Qualified supported subset |
| Immutable graph / literal-prefix builder | Qualified child-first traversal and terminal identities; literal-prefix control |
| PriorityIndex | Bounded proof and deterministic policy qualified in restricted scope; general registry/composite integration pending |
| Continuation matcher | Integrated interpreted continuation and native resource limits qualified; build-time depth feasibility review open |
| Motif-oriented construction | Production builder and eight-entrypoint family qualified; lexical and depth corrections qualified; namespace isolation, failure reuse and finer decomposition open |
| Registry-derived adjacency | Production registry ordering implemented; exact ambiguity-winner qualification pending C06 |

## Ordered completion gates

Work on the existing branch in independently qualified changes. Update this document as gates close; do not generate a new report per experiment. No new issue, PR, branch or merge without approval. Previous P/R/M identifiers below preserve traceability; this sequence consolidates rather than discards their outstanding requirements.

| Gate | Work and exit evidence | Traceability |
|---|---|---|
| C00 | Reconcile accepted Q01–Q05 and A01–A10, document actual current state and evidence. | R00; this consolidation |
| C01 | Correct graph traversal and acceptance. Child-first, edge-priority, candidate-first DFS; internal accepting identities and deterministic identical-path policy; empty record distinct from failure; nullable child succeeds or falls back to terminal. Tests for parallel edges, topology, offsets, transactional assignments. | P05, R03/R04; F03/F06–F10/F20; D03/D09 |
| C02 | Validate loader and dependency graph. Deterministic enumeration, duplicate policy, significant whitespace, undefined references, linear cycle detection, depth/size budgets and explicit errors. Replace NetworkX loader dependency analysis with standard-library adjacency lists and linear-time topological sorting or cycle detection. | P07, R01; F11–F14/F21 |
| C03 | Complete reusable motif registry with actual base/complex roles, explicit entrypoints and generated composites. Preserve semantic matcher source/options and extraction metadata separately from execution instrumentation. Avoid classification by capture destination or misleading base: prefixes. | R01, A01/A06; M25 follow-up |
| C04 | Consolidate matcher interface and continuation implementation, including selective capture extraction. Qualify native order, same-endpoint alternative captures, conversion/conflict rejection, original subject offsets, interpreted reentry and exception propagation; explicit depth, native and overall search limits and recovery. No nested JIT until separately qualified. | P06/P07, R04, M16–M21; F10/F17/F19 |
| C05 | Implement conservative motif-first decomposition and shared construction. Preserve literals, operators, unnamed references, context and dependent expressions; keep necessary composites, reject unsupported syntax. Share only compatible transitions; use complete-rule and independent expansion fixtures. | P02/P03, R02/R03; F01–F05/F20 |
| C06 | Integrate registry-wide ranks and immutable ordered adjacency. Verify supported inclusion/equivalence/UNKNOWN, isolated unions, override constraints, policy ties, fixed-rulebase reproducibility, actual composite sources and independent expected ambiguity winners. Do not confuse language equivalence with transition identity. | P04, R03, M25; F08/F16/F18 |
| C07 | Integrated correctness qualification before public replacement. Explicit supported entrypoints, Gerhards examples, Zeek/Bro and representative corpus, real/synthetic malformed inputs, independent candidate-first oracle or golden cases, resource/concurrency/error contracts. Qualify supported library initialization without treating every capture-bearing definition as an entrypoint. | P08, R00.6/R06, F19; M24/M25 follow-up |
| C08 | Integrate the replacement into GrokLogNorm, qualify the public contract and remove superseded runtime and dependencies when no longer used. Complete NetworkX removal after loader migration and qualified replacement of the legacy PDAG. Preserve baseline and regression evidence. | P05/P10, R06/R08 |
| C09 | Performance qualification after correctness: compare sequential whole-rule PCRE2, independent motif paths, literal-prefix control, shared motif paths with simple ordering and registry ordering under equivalent winner/extraction contracts. Measure compilation, memory, throughput/latency and actual work counts separately. Evaluate optional literal compaction and other changes only if justified. | P09, R05/R07; F15 |

C00 and C01 are complete (C01: [47381652975](https://github.com/zbalkan/pdag/actions/runs/47381652975), 93 tests per OS). C02 and post-review corrections passed ([47411890390](https://github.com/zbalkan/pdag/actions/runs/47411890390), [47434279073](https://github.com/zbalkan/pdag/actions/runs/47434279073)). C03 passed [47436845382](https://github.com/zbalkan/pdag/actions/runs/47436845382); C04 passed [47551697082](https://github.com/zbalkan/pdag/actions/runs/47551697082); C05–C09 remain open; existing qualified components are reusable evidence, not gate completion. M23A remains deferred. No implementation gate may close on documentation alone.

## Post-C02 review corrections

Qualified in [47434124838](https://github.com/zbalkan/pdag/actions/runs/47434124838) and [47434279073](https://github.com/zbalkan/pdag/actions/runs/47434279073): direct Unicode predicate witnesses, fixed integer conversion budget and resource error, Q03 eligible-class override order, native field-path validation, definition-file parsing, legacy loader diagnostics and canonical invalid-grammar checks. The replacement registry exposes InvalidRulebaseError; the legacy loader/runtime interface remains until C08. No proof grammar expansion. Optional reachability checks, benchmark-harness relocation and stronger CI artifact pinning are not immediate gates; revisit only with demonstrated value. C04/C07 still require integrated resource and error qualification; C09 retains performance work.

## C03 registry qualification

The replacement registry compiles every supplied definition and generated composite through GrokRuleCompiler, records actual compilation roles and explicit entrypoints, retains raw and expanded executable sources plus extraction metadata, and projects named extraction groups from validated expanded sources for textual language comparison. It computes ranks once for the supplied inventory, including raw definitions for isolated-union checks, then publishes read-only entries. Generated composites are supplied by the caller until C05 implements decomposition. C03 does not establish contextual dominance or production traversal. C06 must assign final ranks after actual decomposition has supplied all generated motifs. The existing family pilot exercises the registry but remains a research graph.

## C04 continuation matcher

The first production continuation component uses interpreted PCRE2 callouts, selective capture retrieval and invocation-local callbacks. Shared budgets bound candidate events, matcher calls and nested matcher depth. Component tests passed on all three platforms ([47493942707](https://github.com/zbalkan/pdag/actions/runs/47493942707)). The binding does not expose native match-context limit setters; compiler-controlled PCRE2 directives lower native per-invocation match (1,000,000), depth (1,000) and heap (8,192 KiB) limits. These provisional defaults are execution policy, not semantic proof inputs. Native resource errors -47, -53 and -63 map to NormalizationResourceError with the original cause; other errors propagate unchanged. Match, depth and heap exhaustion before a callout, nested propagation and recovery passed integrated CI. The original heap fixture incorrectly assumed a capture-heavy nonmatching subject could not exhaust resources; 41768fe added a literal guard to distinguish ordinary no-match. Heap exhaustion is exercised with a capture-heavy native expression. Neither per-invocation native limits nor application event limits alone guarantee a wall-clock bound. The graph now uses a shared SearchBudget for iterator and continuation transitions. Iterative traversal is retained for literal/iterator paths; native transitions reenter the same search within the native callback. Tests exercise exact candidate-first winners, same-endpoint rejection, child-first fallback, shared budgets, native error propagation, concurrent graph reuse and a long literal path. The existing terminal matcher and prefix builder remain regression controls. C04 passed integrated CI on Linux, Windows and macOS (125 tests each).

## C05 initial motif-first construction

The new builder decomposes validated raw rules into literal atoms, independent Grok references (including capture-bearing and unnamed references), and necessary intact suffix composites. Top-level alternation and expanded match-start assertions retain the whole expression; quantified atoms and ignored-comment/option boundaries are not split. Literal escapes are decoded only for a small explicit set. Other syntax remains intact in the suffix. This conservative first pass is not a general regex AST or a claim that every retained suffix is irreducible. Generated composite identities are deterministic and collision-free; rank calculation uses the complete registry, with literal-first policy as in M25. Exact reference spelling and extraction annotations determine sharing, not textual-language equivalence. Matcher objects are reused and actual common graph edges are shared. C05 initial tests cover lexical boundaries, capture identity, contextual expressions, independent canonical single-rule results, combined golden results except the two C06 precedence cases, and insertion-order invariance. Initial C05 implementation passed [47552033833](https://github.com/zbalkan/pdag/actions/runs/47552033833), 129 tests per OS (387 executions). The next qualification runs the actual production graph over the 48 existing family subjects and two additional host-list cases, compares every single-rule result against the whole-rule reference, verifies combined membership and exact extraction, and checks reverse-order topology/results. It also inventories decomposition of all capture-bearing definitions without implicitly selecting them as entrypoints. Family ambiguity winners remain diagnostic until C06. Production qualification passed [47552652035](https://github.com/zbalkan/pdag/actions/runs/47552652035) at [8be4616](https://github.com/zbalkan/pdag/commit/8be46163209b03cc5cc54752fda44c51bb4f09a6): 130 tests per OS (390 executions). All platforms reported identical results: 50 subjects, 38 matched (21 ambiguous), 12 rejected, 400 single-rule comparisons without discrepancy, eight observed entrypoints, deterministic combined topology/results, and 31 shared versus 105 independent nodes (70.5% reduction). The graph has 11 literal, 11 motif and eight composite edges, with 20 distinct matcher objects. Corpus inventory: 191 capture-bearing definitions, 64 fully decomposed, 92 partially decomposed, 35 entirely composite, 131 with independent motifs, 454 motif and 1662 literal occurrences before sharing. The 127 retained composites begin with group syntax (82), escapes (29), other syntax (11), classes (3), assertions (1) or references (1). These categories describe syntax, not proven dependencies. The longest suffixes include CLOUDFRONT_ACCESS_LOG (1433 characters, entire expression), NAGIOSLOGLINE (1015/1029), ZEEK_HTTP (989/1184), NETSCREENSESSIONLOG (984/1076), BACULA_LOG (978/1039) and HAPROXYHTTPBASE (940/1106).

### Algorithmic conformance review — approved corrective sequence

Review baseline 8efbbeb; normative contract ADR-0001. Preserve candidate-first DFS, child-first acceptance, original-subject offsets, native backtracking and transactional extraction. Prioritise algorithmic deviations over further decomposition.

| Priority | Finding | Required disposition |
|---|---|---|
| P0 | V02: lexical scanner disagrees with PCRE2_ALT_BSUX escape semantics | Reproduce using pinned Python binding; align lexical boundaries or explicitly reject unsupported forms. Verify classification, capture metadata and whole-expression equivalence. |
| P0 | V03: decomposed path can inherently exceed continuation depth | Qualify boundary cases at 32 and 33 native transitions. Establish build-time feasibility under default limits; preserve candidate order and extraction when retaining composites, or reject unsupported configurations explicitly. Do not silently increase runtime limits. |
| P1 | V05: generated definitions can repair undefined original references | Validate original namespace independently; regression-test direct registry construction. |
| P1 | V09: repeated exploration of failed subproblems | Investigate and qualify sound failure reuse before finer decomposition; see the V09 acceptance gate below. |
| P1 | V04: conservative suffix decomposition | Proceed only after P0 corrections qualify; measure structural gain and preserve native semantics. |
| P1 | V06: exact ambiguity winners | C06 independent golden or oracle qualification after decomposition stabilises. |
| P2 | V07: aggregate resource consumption | C07 representative workload qualification; no new resource subsystem without evidence. |
| P3 | V08: stale component summary | Reconcile documentation with existing CI evidence. |

V01 is invalidated: pinned pcre2.py 0.7.1 disables backslash-C in compilation and build configuration. A regression test may document the existing safeguard. V02 native-option mismatch is established; V02, V03 and V05 require pinned-binding end-to-end regression evidence before claiming resolution. No architectural redesign or new dependency is authorised.

V02 correction: the shared escape scanner now follows the pinned binding's ALT_BSUX handling of hexadecimal and Unicode escapes. Braced text after a non-hexadecimal backslash-x is scanned as active regex syntax, not an opaque escape. Direct native binding witnesses, compiler extraction, quoted islands, missing references, loader classification, graph normalization and semantic projection are covered by new regressions. Backslash-C rejection is also covered. Qualified by [CI 47565682492](https://github.com/zbalkan/pdag/actions/runs/47565682492): 133 tests per OS, all three new lexical regression methods passed on all platforms. V02 closed; V01 binding safeguard regression-qualified. V03 subsequently qualified.

V03 implementation: the default continuation-depth constant is shared by the runtime budget and decomposition planner. A plan with more than 32 native transitions retains its original raw suffix beginning at the 32nd native transition; an existing terminal composite also consumes one native slot. Exactly 32 independent native transitions remain legal when the remainder is literal-only. No runtime limit changes. New tests cover 31/32/33/40 transitions, escaped literal preservation, whole-expression extraction, reduced caller budget errors and recovery, existing suffixes, nullable motifs and candidate-first sharing. The transformation can alter graph topology and generated registry ranks for long rules; general ambiguity precedence remains C06. Qualified by [CI 47572399261](https://github.com/zbalkan/pdag/actions/runs/47572399261), 135 tests per OS. V03 closed within the structural-depth scope.

V05 implementation isolates compilation of original definitions from generated composites. Direct registry regressions cover selected and unused definitions, capture-bearing references and transitive dependencies; valid generated-to-original references remain supported. Qualification pending.

### V09 — repeated failed-subproblem exploration (accepted corrective gate)

Peer review reports combinatorial growth on synthetic variable-width motifs and a short malformed NAGIOS_SERVICE_ALERT line exhausting the default budget. These measurements require independent reproduction; A07 correctly distinguishes exhaustion from no-match. No unconditional polynomial runtime guarantee is adopted. Complete V05, then V09 before V04.

1. Reproduce Nagios default-budget exhaustion and synthetic growth with deterministic work counters; independently demonstrate the unsafe ancestor/subtree-only cache criterion using repeated ancestor assignments.
2. Establish conservative eligibility for failure reuse at (node, offset): ancestor capture occurrences must be internally conflict-free by construction and must not overlap by equality or prefix with downstream paths. Restrict analysis to qualified trie topology and subject/offset-dependent matchers, or abstain. Optional captures may be absent; duplicate occurrences must not be collapsed before conflict analysis.
3. Cache only normally completed failures in bounded invocation-local storage; never cache exceptions as no-match. Preserve typed extraction, logical candidate-first precedence, nullable motifs, repeated-field and scalar/object conflicts, resource-error propagation, recovery and concurrent isolation.
4. Qualify against canonical and production family fixtures and the reproduced workloads. Report matcher invocations, candidate events, cache entries and memory separately; avoid timing thresholds as correctness criteria. State conditional state-expansion bounds only, not a polynomial bound on native backtracking or ineligible states.
5. Keep literal compaction, dispatch tuning, registry proof acceleration and assignment representation changes deferred to C09. Do not remove resource accounting for literal work or change runtime limits solely to improve measurements.

C05 remains open. After the corrective gates above, assess isolated top-level groups and other independently matchable atoms as bounded composite transitions, rather than retaining the entire remaining suffix. Zeek/Bro's repeated tab-delimited optional-field groups provide concrete differential fixtures. Preserve each group's internal alternatives, capture order, quantifiers and option scope; retain whole expressions where match-start or other contextual dependencies require them. Do not introduce a general regex AST or rewrite the regex engine. Before adopting finer decomposition, qualify native continuation depth (current default 32), resource-error propagation, exact single-rule extraction, and candidate-first combined traversal. More transitions can increase native nesting; do not silently relax the limit or claim a speed improvement. Re-run the same corpus inventory to assess the actual gain. C06 must qualify exact specificity and overlap winners after generated motif identities are final.

## NetworkX replacement (staged dependency retirement)

NetworkX originally served two independent purposes: loader dependency analysis and the mutable legacy parsing graph in `src/pdag.py`. C02 replaced the former with standard-library graphlib; C08 will retire the latter. Do not introduce another general-purpose graph dependency.

| Gate | Required change and exit evidence |
|---|---|
| C02 | Replace loader DiGraph and exhaustive simple-cycle enumeration with adjacency lists and linear-time dependency validation/order. Test undefined references, cycles, shared dependencies and deterministic classification. Retain the package while the legacy runtime uses it. |
| C05–C07 | Construct and qualify the specialised immutable PDAG in `src/normalization_graph.py`, including parallel transitions, priority-ordered adjacency, acyclicity, accepting identities and exact canonical fixture outcomes. No separate legacy graph rewrite. |
| C08 | Switch the public runtime to the qualified replacement, remove obsolete legacy graph code, audit repository imports and dependency declarations, remove NetworkX from dependency metadata and any applicable lockfiles, and qualify clean installation, dependency consistency and full cross-platform regression without NetworkX. |

The rationale is correctness, appropriate data structures and reduced dependency footprint, not an unmeasured performance claim. Retain historical evidence; performance comparison remains C09. C02 is qualified; C08 remains open.

## Canonical grammar fixture

[Data-only fixture](tests/fixtures/canonical_pdag/normalization-grammar.json) and [qualification guide](tests/fixtures/canonical_pdag/README.md) are permanent, untimed correctness evidence, separate from Zeek and performance experiments. The 13 groups contain 34 explicit entrypoints, 81 subjects (48 successful, 33 rejected, five ambiguous among successful), and three invalid grammars. Common and group definitions are reusable, including capture-bearing definitions. The independent fixture expansion and compiler expansion are compared through the complete-rule reference for exact typed records and eligible rule sets. This initial test does not qualify combined-rule traversal, motif sharing, precedence, compaction, resource bounds or concurrency; these remain C02/C04-C07 obligations. C05/C06/C07 must assert the fixture's exact golden winner, not merely membership in the eligible set, and check shared executable transitions and permutation invariance. T03 reconvergence and literal compaction remain optional per ADR; do not mark unavailable structural checks as passed. No change to accepted priority or traversal policy.

## Required regression coverage

| Area | Cases |
|---|---|
| Graph / terminal | Same field with different matcher; same matcher with different extraction/conversion; shared compatible prefix; parallel edges; cycle rejection; accepting nonleaf; nullable child; failed child; identical paths with distinct rule identities; successful empty record |
| Compiler / loader | Exact literals and whitespace; significant trailing spaces; unnamed and nested references; capture annotations; malformed/duplicate/undefined/cyclic definitions; lexical islands; bounded expansion; unsupported options |
| Native candidates | Greedy/lazy DATA followed by END; adjacent variable-width fields; equal-endpoint different captures; atomic/possessive expressions; alternation; nullable matches; missing versus empty; contextual assertions and Unicode offsets |
| Extraction | Typed conversions, nested paths, identical repeated assignments, value and shape conflicts, no failed-path leakage, alternate candidate recovery |
| Precedence | Verified inclusion, equivalence, UNKNOWN, isolated union, conflicting overrides, canonical ties, input-order independence and independent golden ambiguity winners; unsupported contextual relations not inferred |
| Resources | Invalid rulebase, no match, rejected extraction, resource exhaustion, engine error, state recovery, concurrency, depth and native limits; no silent failure conversion |

## Qualification evidence

All results below are historical and revision-specific. Run links retain the detailed observations; no new tests were executed by documentation consolidation.

| Experiment | Evidence and conclusion |
|---|---|
| Early registry / graph | [46989046526](https://github.com/zbalkan/pdag/actions/runs/46989046526): 171 base motifs, ten reference precedence pairs; eight automatic strict proofs plus two isolated-union inclusions with independent witnesses, ten correct. Restricted proof grammar only. |
| P01 reference | [47052365225](https://github.com/zbalkan/pdag/actions/runs/47052365225): complete-rule extraction oracle with terminal callout, independent fixtures. |
| P02 compiler | [47055575932](https://github.com/zbalkan/pdag/actions/runs/47055575932): supported whole-rule Grok subset qualified. |
| P03 literal control | [47109437496](https://github.com/zbalkan/pdag/actions/runs/47109437496): conservative prefix trie and composite suffixes. |
| P04 composite control | [47127176095](https://github.com/zbalkan/pdag/actions/runs/47127176095): 191 complex definitions compiled, 521 nodes/520 edges, seven branching nodes, one reordered adjacency; two DISJOINT proof calls, no strict proofs, five supported and 192 unsupported grammar-build attempts. Local HTTPD annotation correction retained. Not evidence of motif sharing or general precedence. |
| M16–M19 continuation | [47218842836](https://github.com/zbalkan/pdag/actions/runs/47218842836): 79 tests per OS; pcre2 0.7.1/native 10.47 interpreted reentry, candidate order, Unicode, abort and concurrency tested. Eager/replay/continuation comparison favours continuation for early success without replay's repeated work. Application budgets tested, native limits not qualified; no nested JIT claim. |
| M20 motif sharing | [47219562085](https://github.com/zbalkan/pdag/actions/runs/47219562085): 80 tests per OS, 44 cases, 32 matched/12 rejected/0 ambiguous; 31→17 nodes, same nine matcher entries; DNS calls 324→108, events 660→96; rejected calls 124→62. Not general latency superiority over whole-rule PCRE2. |
| M21 selective capture | [47292229463](https://github.com/zbalkan/pdag/actions/runs/47292229463): 82 tests per OS; 44 cases equal; IP retrieval 76→1 per candidate, typical connection retrievals 173→23. Retain; production integration pending. |
| M22 atomic envelope | [47319613935](https://github.com/zbalkan/pdag/actions/runs/47319613935): 84 tests per OS, 44 equal cases, only timestamp matcher qualified; marginal/inconsistent benefit. Defer. |
| M23 rejection profile | [47324061706](https://github.com/zbalkan/pdag/actions/runs/47324061706): 85 tests per OS; shared rejected cohort 62 matcher calls, 208 candidates, 1,708 capture retrievals, 1,520 from IP; NOTSPACE 108 candidate events. Diagnostic profile, not native cost attribution. M23A deferred. |
| M24 eight-entrypoint family | [47370227194](https://github.com/zbalkan/pdag/actions/runs/47370227194): 86 tests per OS; 48 cases, 20 ambiguous, 12 rejected; 105→31 nodes, 19 matcher entries. Isolated path/selected record checks pass. |
| C01 graph acceptance | [47381652975](https://github.com/zbalkan/pdag/actions/runs/47381652975): 93 tests per OS; child-first and candidate-first traversal, terminal identities and fallback. |
| C02 loader | [47411890390](https://github.com/zbalkan/pdag/actions/runs/47411890390): 100 tests per OS; deterministic dependency loading, cycle/undefined/duplicate rejection and expansion bounds. 191/191 complex definitions compiled. |
| M25 registry ordering | [47372717736](https://github.com/zbalkan/pdag/actions/runs/47372717736): 88 tests per OS; 44 cases, 16 ambiguous, three reordered nodes, zero changed results; 15 registry keys/14 ranks. Does not independently prove desired winners or full registry specificity. |

M24/M25 share compiler expansion with their reference, so they qualify traversal relative to that expansion. Historical M25 used instrumented composite sources, omitted raw_patterns and mislabelled reusable complex host definitions. C03 replaces that registry with the actual registry, including all definitions and generated family suffixes; production graph integration and independent winners remain C05–C07. Whole-rule calls and motif calls are not equal-cost units. Shared CI timings are diagnostic, not representative throughput.

## Historical source findings and traceability

Legacy defects F01–F10 (tokenization, whitespace, field-key sharing, slicing, mandatory fields, leaf-only acceptance, falsy success, ignored ranks, mutable topology, single-result matching) are being addressed through replacement rather than separate legacy repairs. F11–F14/F21 (loader, dependency validation and bounds) passed scoped C02 qualification; F16/F18/F20 (composite priority, stability and contextual equivalence) remain C05/C06; F17/F19 (extraction-sensitive continuation and budgets) remain C04/C07; F15 (tuple copying) is deferred unless measured need. Exact first legacy EXIM construction exception is source-supported, not independently rerun. Reference doc inaccuracies concerning ordinary literal loading, nullable motifs and terminal precedence are recorded in the architecture; no edits to the liblognorm fork are required.

Pinned predecessor documents remain available without duplicating them in the current tree:

- [Original qualification checkpoint (P01–P10, F01–F21, detailed proofs and corpus)](https://github.com/zbalkan/pdag/blob/ef1eda3d7bde0d5ab5c9ffc050e22a700dc76e1c/docs/qualification/deterministic-normalization-checkpoint.md)
- [Continuation matcher qualification (M16–M19, detailed measurements and binding limits)](https://github.com/zbalkan/pdag/blob/ef1eda3d7bde0d5ab5c9ffc050e22a700dc76e1c/docs/qualification/continuation-matcher-qualification.md)
- [Zeek motif-sharing pilot (M20, work counts and timing samples)](https://github.com/zbalkan/pdag/blob/ef1eda3d7bde0d5ab5c9ffc050e22a700dc76e1c/docs/qualification/zeek-motif-sharing-pilot.md)
- [Original correctness-first decision (A10)](https://github.com/zbalkan/pdag/blob/ef1eda3d7bde0d5ab5c9ffc050e22a700dc76e1c/docs/qualification/correctness-first.md)

Original main baseline [f6c34b09](https://github.com/zbalkan/pdag/tree/f6c34b0910a6a34aff9c2104f1e5f62263994418); experimental reference [8cf260a0](https://github.com/zbalkan/pdag/tree/8cf260a013c7442fb0fe932bd062beec31e1bcb2). Reference liblognorm revision 8b92d01d5bcc7ca742382bc6c8f2d68462956af5. Prior documentation is historical evidence, not a competing roadmap.
