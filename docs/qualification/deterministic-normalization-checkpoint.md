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

## Source review (2026-12-03)

Reviewed development baseline [e3b5f512](https://github.com/zbalkan/pdag/tree/e3b5f5125bddea9789a31bf741733d15cb1ad148) against the liblognorm v2 walker [8b92d01d](https://github.com/rsyslog/liblognorm/tree/8b92d01d5bcc7ca742382bc6c8f2d68462956af5). The architectural decisions are supported by the reference source, but the active legacy runtime fails the intended normalization contract. The replacement components remain unintegrated. The following findings are static source observations, not newly executed regression results.

| ID | Severity | Finding and evidence | Disposition |
| --- | --- | --- | --- |
| F01 | Critical | [Legacy rule tokenizer](../../src/pdag.py) extracts Grok references only and discards surrounding literals/operators. | Replace with semantics-preserving compiler. |
| F02 | High | Legacy regex parser silently skips whitespace. | Preserve explicit rule whitespace. |
| F03 | Critical | Legacy path cache keys on parent and field name, not matcher identity; distinct motifs assigning the same field can merge incorrectly. | Share only semantically identical transitions. |
| F04 | High | Legacy regex parser slices subject at offset. | Match original subject with offset. |
| F05 | High | Legacy builder rejects unnamed references. | Support non-extracting motifs. |
| F06 | High | Legacy traversal accepts terminal nodes only when childless. | Explicit full-consumption acceptance. |
| F07 | High | Legacy recursion tests result truthiness, rejecting empty successful records. | Distinguish empty record from None. |
| F08 | High | [Public runtime](../../src/grok_lognorm.py) builds registry but does not pass its ranks to legacy PDAG. | Integrate replacement graph and priority registry. |
| F09 | Medium | Legacy finalized attribute does not enforce immutability. | Use frozen adjacency. |
| F10 | High | Legacy matchers return one endpoint, missing valid continuations. | Conservative composition and qualified continuation handling. |
| F11 | High | [Loader](../../src/rule_loader.py) overwrites duplicate definitions with a warning and does not sort file enumeration. | Define deterministic duplicate policy and test it. |
| F12 | Medium | Loader strips trailing whitespace from definitions. | Preserve significant pattern text. |
| F13 | High | Missing references can survive loader validation. | Reject invalid references before runtime construction. |
| F14 | Medium | Reference expansion in [type builder](../../src/grok_type_builder.py) has no explicit size/depth budget. | Bound expansion and report failure. |
| F15 | Medium | [Replacement graph](../../src/normalization_graph.py) concatenates assignment tuples on each step. | Keep baseline; profile before changing. |
| F16 | High | Base motif ranks do not establish composite-transition precedence. | Specify and test local precedence for compiled transitions. |
| F17 | High | [Terminal composite matcher](../../src/regex_transition.py) returns one capture assignment and rejects failed conversion without retry. | Qualify capture retries after conversion or assignment conflicts. |
| F18 | Medium | [PriorityIndex](../../src/priority.py) total ordering may change the relative rank of existing incomparable motifs when registry membership changes. | Specify stability contract and test. |
| F19 | High | Replacement graph does not enforce a traversal/endpoint budget. | Establish resource and public error contracts. |
| F20 | Medium | Standalone language relations are not contextual transition equivalence. | Do not merge based on language proofs; test assertions and offsets. |
| F21 | Medium | Loader enumerates all simple cycles although one cycle diagnostic suffices; detection exceptions become warnings. | Use linear-time cycle detection, fail closed. |

The replacement graph already implements immutable adjacency, parallel edges, canonical tie keys, cycle detection, iterative DFS, multiple candidate endpoints, transactional assignments and explicit acceptance. It does not yet implement automatic prefix sharing or compile Grok rules. Existing tests qualify these primitives separately.

### Algorithmic bounds and counterexamples

For a prefix trie with T transition occurrences and hash-based construction, expected insertion work is O(T), excluding variable-length key hashing, expansion and regex compilation. Adjacency sorting costs the sum of d(v) log d(v) over nodes, where d(v) is outgoing degree. Validation is O(V+E); graph storage is O(V+E), excluding compiled matchers. Acyclicity bounds graph depth but does not bound the number of endpoint choices. General DAGs with reconvergence can have exponentially many paths. A prefix trie has at most the represented rule paths, but endpoint backtracking can revisit transitions at different offsets. PCRE2 work is a separate cost.

With one assignment per transition on a path of length k, immutable tuple concatenation copies k(k+1)/2 references. This is an analytical bound, not a measured bottleneck. Retain it until profiling justifies a journal.

The proof engine uses bounded Thompson NFAs and product-state exploration, with source length 4096, NFA states 512, repetition 32, nesting depth 32 and product states 2048 as current limits. Pairwise registry analysis can examine n(n-1)/2 pairs (14,535 for 171 motifs before reductions). These are analytical upper counts, not measured initialization work. Unknown relations remain policy-ordered.

Use the following cases as mandatory differential regressions; the expected behaviour is stated here, not recorded as a new passing test:

| Case | Expected outcome |
| --- | --- |
| Lazy DATA followed by literal END | Match a nonempty message before END; do not stop at empty local match. |
| Greedy DATA followed by literal END | Leave the required suffix available. |
| Adjacent variable-width integers on 1234 | Discover a valid split and respect complete-rule capture preference. |
| Lookbehind at nonzero offset in x123 | Preserve preceding x. |
| Word-bounded digits versus unbounded digits on 123a | Standalone equivalence does not imply anchored prefix equivalence. |
| Two rules INT:value and IPV4:value | Distinct matchers survive prefix construction. |
| Accepting node with outgoing transitions | Accept a full-consumption record even if children exist, per ADR. |
| Conversion or conflict rejection with another valid capture assignment | Continue candidate search under the accepted extraction contract. |

JIT size measures generated code, not language inclusion: captures can increase code size without changing accepted strings, and alternation can increase code size while broadening a language. Retain JIT-only and weighted metadata as experimental controls. Do not record unarchived native experiment measurements as reproduced qualification evidence.

## P01 — Complete-rule reference normalizer

The test-only reference in `tests/reference_normalizer.py` compiles independently expanded whole PCRE2 expressions with explicit capture-to-field mappings. It deliberately does not use the Grok compiler, graph builder, graph traversal or priority index. The conversion policy is shared with the existing matcher; nested extraction and conflict checking are independently implemented. The fixtures are manually expanded examples of the supported Grok subset, rather than outputs from the production compiler. P02 must compare its expansion against independent reference fixtures.

The oracle distinguishes ordinary first textual full matches from first extraction-valid full matches. The latter uses a terminal callout after a noncapturing wrapper and explicit end-of-subject assertion; a rejected record causes PCRE2 to continue backtracking. The tests exercise greedy/lazy consumption, adjacent fields, Unicode, optional/empty captures, conversion rejection, conflicting values and shapes, and top-level alternatives. All applicable rule results may be enumerated without selecting an inter-rule winner. Existing explicit callouts, verbs/directives, recursion/subroutines, match-start reset and duplicate-name mode are conservatively excluded from the instrumented subset; this is not general PCRE2 instrumentation. NOOPT and callout overhead are reference-only, not production performance claims.

Status: implemented and passed cross-platform qualification in [run 47052365225](https://github.com/zbalkan/pdag/actions/runs/47052365225). The production compiler and integration remain outstanding.

## P02 — Whole-rule Grok compiler

Added `src/grok_rule_compiler.py` consuming the existing base/complex classifier outputs. It expands named and unnamed references into grouped PCRE2 source, allocates unique capture identifiers per occurrence, and translates native named captures (including ECS bracket paths) into explicit extraction metadata. Dotted bare fields remain literal field names; bracket paths are nested. The compiler preserves surrounding regex syntax, whitespace, alternation, assertions, quantifiers, atomic groups and supported inline flags. Regex lexical islands (escaped characters, character classes, quoted literals and comments) are not interpreted as Grok references. Repeated captures retain PCRE2's last participating capture semantics; repeated assignments remain subject to Q05.

The supported subset excludes capture references/subroutine calls, branch-reset and conditional groups, explicit callouts, directives/control verbs, match-start reset, extended/duplicate-name modes and other unrecognized group constructs. This is a conservative compilation boundary, not a claim of full Logstash compatibility. Malformed references, unsupported conversions, cycles and invalid PCRE2 compilation raise a rule-specific error. Temporary depth and expanded-source guards bound recursion and per-fragment output; the general rulebase/resource contract remains P07.

Independent reference expressions test literal preservation, nested aliases, greedy/lazy captures, assertions, native names, duplicate assignments, alternation and extraction-sensitive candidates. Representative existing Zeek and Rails rules and selected real Zeek sample records are covered. Full corpus compatibility remains P08. No production graph integration or retry algorithm has changed.

Status: passed cross-platform qualification in [run 47055575932](https://github.com/zbalkan/pdag/actions/runs/47055575932).

## P03 — Conservative literal prefix construction

Added a deterministic literal trie over compiled rules with terminal composite suffixes. Only unconditional ASCII literal prefixes are extracted; alternation and start-offset assertions conservatively disable splitting. Quantified atoms stay in the suffix. Captures, variable-width motifs and dependent expressions remain intact. Distinct terminal matchers retain their capture metadata. Zero edge priorities are placeholders pending P04, not a qualified inter-rule policy. Differential tests use independent first textual matches; extraction-sensitive retries remain P06. Character-wise trie construction is a correctness baseline; compression or finer motif splitting requires evidence of value.

Status: passed cross-platform qualification in [run 47109437496](https://github.com/zbalkan/pdag/actions/runs/47109437496).

## P04 — Local composite precedence

Sibling edges are ranked by the existing PriorityIndex over the union of complete-rule textual languages reachable through each edge. At a shared literal prefix these languages are comparable without assuming independent suffix context. Named captures are projected only within a conservative lexical subset; no equivalence of extraction is inferred. Unsupported unions remain UNKNOWN. Distinct edges are retained even for equal textual languages. Local administrative overrides identify (prefix, edge kind, edge value); strict inclusion cannot be reversed. Canonical literal-before-terminal and rule-name keys resolve policy ties. Ranks are local and reproducible for a fixed rule set; adding unrelated branches may change ranks or relative order of incomparable classes. No global rule precedence is claimed. Tests cover strict inclusion, equivalent extraction-distinct edges, union branches, overrides, and insertion-order independence. Corpus proof coverage, initialization cost and memory measurements remain outstanding; P04 is not fully qualified.

### P04 follow-up qualification

Initial regression CI passed in [run 47115923052](https://github.com/zbalkan/pdag/actions/runs/47115923052). Capture projection now copies complete character classes and abstains around comments/escapes. Composite proofs conservatively abstain from outer word-boundary stripping, which is not generally justified for alternation. Added lexical regressions and a Linux corpus experiment comparing canonical order against inclusion order, reporting compile rejections, actual proof calls, changed adjacencies, three initialization samples and Python allocation peaks. Native memory and normalization throughput are not measured here. Results pending; no claim of practical superiority.

### P04 corpus evidence and follow-up

Run [47116553448](https://github.com/zbalkan/pdag/actions/runs/47116553448): 71 tests passed on each of three platforms. Of 191 complex rules, 189 compiled. Graph: 519 nodes, 518 edges, 7 branching nodes; one adjacency changed. Instrumented comparison calls: 16,339 UNKNOWN and 2 DISJOINT, no strict inclusion. Canonical median 49.27 ms, inclusion median 64.70 ms; peak Python allocations 785,241 vs 2,478,191 bytes. Not native memory or throughput evidence.

Both HTTPD rejections stem from the upstream ECS pattern's trailing question mark inside the field annotation. Upstream [definition](https://github.com/logstash-plugins/logstash-patterns-core/blob/main/patterns/ecs-v1/httpd) and [specification tests](https://github.com/logstash-plugins/logstash-patterns-core/blob/main/spec/patterns/httpd_spec.rb) support the ordinary nested code field. Corrected the local pattern only; the enclosing proxy clause is already optional. Added full-rule extraction regressions.

Avoid caching comparisons where either automaton is absent; identical-source and fallback equivalence checks remain unchanged. This is a semantics-preserving optimization of the existing priority index, not a change to Q02/Q03. Added instrumentation for grammar acceptance and exact changed adjacency order. The new comparison-call count excludes unsupported short circuits and therefore is not directly comparable as a coverage percentage with the earlier run. Base motif ranks alone do not prove inclusion of arbitrary composites. No new heuristic scoring adopted. Qualification pending.

## Pending gates

| Gate | Required work | Exit evidence |
| --- | --- | --- |
| P01 | Establish complete-rule PCRE2 reference normalizer for supported Grok syntax. | Reference tests cover full consumption, captures, nested fields, conversions and explicit distinction between first regex match and first extraction-valid candidate. Enumerate applicable rules where needed; declaration order is not a semantic oracle. |
| P02 | Implement semantics-preserving Grok compiler using the existing classifier. | F01, F02, F04, F05 regressions; literal/operator preservation, native ECS capture translation, nested references, optional groups and alternation; unsupported semantics explicitly rejected. |
| P03 | Establish conservative transition boundaries and prefix sharing. | F03/F10/F20 regressions; differential tests for fixed/variable widths, greedy/lazy matching, assertions, dependent captures and composite suffixes. No arbitrary splitting or suffix minimization. |
| P04 | Define composite-transition precedence and extend priority qualification. | F16/F18 tests; reference inclusion/equivalence/UNKNOWN checks, stable tie policy, no override reversal of proven strict inclusion; compare simple baselines and measure proof coverage, resource exhaustion, initialization time and memory. |
| P05 | Integrate replacement graph and ranks into GrokLogNorm. | F06–F09 regressions through public API; immutable ordered graph, empty results, transactional extraction, deterministic repeated runs; retain corpus. |
| P06 | Qualify extraction-sensitive continuation. | F17 regression cases; compare composite matching and public callouts where required; preserve PCRE2 capture order and context, investigate NOOPT/callback overhead and control verbs. |
| P07 | Harden loader and resource contracts. | F11–F14/F19/F21 regressions; deterministic definitions, significant whitespace, undefined references, cycle diagnostics and bounded expansion/traversal. Distinguish invalid rulebase, runtime error, exhausted budget and ordinary no-match. |
| P08 | Qualify actual corpus. | Gerhards examples, Zeek samples, differential tests, cross-platform result stability and adversarial inputs. |
| P09 | Measure incremental value. | Compare sequential complete-rule PCRE2, independent paths, prefix-sharing with simple precedence, and prefix-sharing with PriorityIndex, under equivalent correctness contracts. Measure initialization, memory, throughput, failed transitions, backtracking and preferred-rule/field correctness. No claim of superiority from suite duration alone. F15 remains profiling-driven. |
| P10 | Complete integration and documentation. | Remove obsolete runtime and NetworkX after loader dependency removal, preserve research lineage and qualification evidence, complete ADRs/article and regression CI before integration. |

Priority experiments may run independently, but production integration must not proceed on the assumption that motif decomposition is already correct. Do not enlarge the automata grammar, introduce a JIT-weighted hybrid, add graph minimization or replace assignment tuples without demonstrated value. Any change to the accepted inclusion/override contract requires an explicit ADR decision.

The legacy GrokLogNorm runtime remains unqualified. The green component-level suite is not a claim that the full normalization programme is complete.
