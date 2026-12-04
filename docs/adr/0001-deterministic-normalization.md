# PDAG — Architecture and engineering decisions

Status: accepted design; production implementation incomplete. Last reviewed 2026-12-04.
Repository: [zbalkan/pdag](https://github.com/zbalkan/pdag). Development: `feat/deterministic-normalization`.
Implementation status, remaining work and historical evidence: [Roadmap](../../ROADMAP.md).

## Purpose

Build a Grok-compatible log normalization engine that extracts structured records, inspired by liblognorm v2's classical parse DAG. Replicate the abstract graph, compatible motif-prefix sharing and priority-ordered depth-first traversal, not the C implementation or procedural parser catalogue. Grok definitions supply all motifs; there are no privileged built-in domain types. Retain PCRE2 and the existing base/complex classification concept. A prefix trie is a sufficient initial DAG. General reconvergence, disconnected custom-type components and the Turbo VM are not requirements.

## Accepted decisions

| ID | Contract |
|---|---|
| Q01 | Selectively consolidate the prototypes; retain PCRE2, classifier and sample corpus. Do not merge the experimental branch wholesale. |
| Q02 | Prefer verified full-match inclusion and equivalence in the supported proof fragment; unsupported or exhausted proofs remain UNKNOWN. Deterministic topological ordering resolves the remaining policy choices. Do not use JIT size, capture count or motif names as semantic specificity measures. |
| Q03 | Optional integer administrative preferences among eligible classes; never reverse proven strict inclusion. Equivalent languages share ranks; conflicting preferences within an equivalent class are invalid. |
| Q04 | Preserve regex consumption and extraction semantics. Use composite transitions where required; investigate native callout continuations rather than reimplement regex backtracking. |
| Q05 | Reject conflicting assignments or scalar/object conflicts; repeated identical values of identical types are idempotent. Explicit aggregation is outside the initial contract. |
| A01 | Base and complex are compilation roles, not a type system. Capture-aware classification is the starting policy. Registry membership does not imply a capture-free base motif. |
| A02 | Motif-first Grok compilation and PCRE2 matching on the original subject at the current offset. Full consumption and transactional extraction; preserve complete-expression semantics where promised. No global rule-order guarantee. |
| A03 | Independent transitions only when semantically qualified; retain necessary composites or explicitly reject unsupported dependencies. No blanket whole-rule fallback as the intended architecture. |
| A04 | Calculate registry-wide ranks at initialization, including generated composites; freeze ordered adjacency. No runtime priority calculation, lookup or sorting. |
| A05 | Candidate-first local DFS: try an ordered edge, explore its candidate's entire continuation, then request the next candidate, then the next edge. First successful normalization wins. |
| A06 | Select eligible normalization entrypoints explicitly, independently of base/complex classification and reusable definitions. |
| A07 | Distinguish invalid rulebase, ordinary no-match, rejected extraction candidate, resource exhaustion and engine failure. Continue after invalid extraction; propagate resource/engine failures. |
| A08 | Explore outgoing continuations before terminal acceptance. Require full consumption and valid extraction. Preserve internal rule identity and deterministic acceptance order. This supersedes the earlier terminal-first provision of ADR-0001. |
| A09 | Permit nullable motifs as dictated by regex semantics. Unknown nullability is conservative, not proof of nullability. Empty capture differs from absent capture. No artificial empty literal edges, no automatic composite/rejection/priority penalty for nullability, no separate nullability engine or runtime nullability lookup. Empty input may normalize. |
| A10 | Correctness, suitable data structures and algorithms, deterministic behaviour, appropriate complexity, simplicity and maintainability precede performance. Establish termination and resource bounds independently. Defer speculative optimizations. |

## Compilation and data structures

1. Load and validate definitions, preserve significant pattern text, define deterministic duplicate policy, resolve references and reject dependency cycles. Use a dictionary of definitions and a dependency graph with linear-time cycle detection; bound expansion depth and size.
2. Classify reusable base motifs and complex definitions. Select entrypoints explicitly. Preserve lexical structure (literals, regex groups, assertions, quantifiers, options, capture annotations). Decompose only at justified boundaries; keep necessary contextual dependencies composite. Generate all required executable motifs before final rank assignment.
3. Construct a mutable rooted DAG using compatible transition identities: matcher semantics, options, capture destination/conversion and contextual dependencies. A hash-indexed per-node transition map is an appropriate trie construction structure. Share actual executable prefixes, not merely compiled regex storage. Retain separate edges for different extraction contracts, even if languages or ranks coincide.
4. Calculate ranks in a dictionary for the reusable motif registry, including complex and generated composite motifs. Capture destinations do not determine ranks. Keep semantic sources separate from callout-instrumented executable sources. Full-match inclusion is not contextual prefix dominance; equal language is not equal candidate ordering or extraction. Composite ranks cannot be inferred by sums or averages of component ranks. Literal precedence, fallback ordering and canonical tie keys are explicit policy. For a fixed rulebase, ordering must be independent of load order; adding definitions can change relative order of incomparable motifs. No stronger stability guarantee is assumed.
5. Apply only qualified graph transformations. Literal compaction is desirable but not a release prerequisite; preserve terminal boundaries, branches, extraction, context and precedence. Validate endpoints, topology, acceptance and canonical ordering, then freeze adjacency tuples. Retain internal rule identity even when multiple definitions share a terminal. Public provenance exposure is not required by the current contract; duplicate/identical-path acceptance needs an explicit deterministic policy.

The graph contains parsing-state nodes, ordered executable edges, integer destinations, and accepting rule identities. Candidate assignments contain typed values and field paths. Separate construction state from read-only runtime topology; matcher thread safety requires separate qualification. Expected trie insertion work O(T) for T transition occurrences with hash-indexed lookup, excluding key hashing and compilation; topology validation O(V+E); finalization O(V+E+sum(d_v log d_v)); storage O(V+E) excluding regexes and metadata. Priority proof requires bounded pairwise comparisons plus ordering, not a constant-cost operation.

## Normalization contract

At each node, visit edges in prepared order. For each native candidate, validate its endpoint (current offset <= end <= subject length), convert only required captures, and explore the destination with candidate-local assignments. If the continuation fails, native matching may resume. After all outgoing alternatives fail, accept the current node only if it is terminal, all input is consumed and the record is valid. An empty record is success, distinct from no-match. Failed paths must not leak extraction state. Preserve absent versus empty fields, typed equality and deterministic rule identity. Use immutable assignment tuples as the baseline.

Original-subject offsets preserve lookbehind and boundaries, but are insufficient by themselves: match-start assertions such as `\G`, option scopes, capture dependencies and atomic/possessive behaviour can constrain decomposition. Equal endpoints may carry different assignments. Qualify candidate ordering and extraction, not just match language. Native continuation callbacks are the preferred experimental implementation; interpreted mode is qualified only in tested scope. Nested JIT remains unqualified. The graph depth bound does not bound candidate count, native matching work or nested component depth. Separate native and application resource budgets and propagate distinct failures. Acyclicity alone does not establish linear normalization time.

## Supported syntax and qualification boundary

The existing whole-rule compiler preserves named/unnamed references, native named ECS fields, grouped expressions, lexical islands and supported options. Bare dotted fields remain literal field names; bracket paths are nested. Repeated captures use native last-participating capture semantics. Conversions are currently strict ASCII decimal integers and finite decimal floats, not a promise of Logstash equivalence. Capture references/subroutines, branch-reset, conditionals, explicit callouts, control verbs/directives, match-start reset, extended/duplicate-name modes and unfamiliar groups are outside the qualified subset. Reject unsupported semantics explicitly. Compiler depth/size guards are not a complete rulebase resource contract.

Maintain a whole-rule PCRE2 oracle for single-rule extraction and independently expanded fixtures. An independent motif traversal oracle or explicit golden cases must establish candidate-first ambiguity winners; full-rule reference membership alone is insufficient. Production integration requires the supported corpus, malformed definitions, nullable/ambiguous inputs, contextual assertions, error propagation, resource and concurrency tests. No production performance superiority is assumed.

## Deferred work

Retain selective extraction (M21) as the appropriate extraction implementation. Defer atomic fast path (M22), boundary pruning (M23A), suffix merging, graph minimization, memoization, custom extraction journals, alternate bindings, native extensions and expansion of the priority proof grammar absent demonstrated need. Literal compaction is optional after correctness qualification. Keep legacy runtime only until replacement qualification and integration; remove superseded code and unjustified dependencies thereafter.

## Reference and lineage

- [Classical liblognorm v2 source](https://github.com/zbalkan/liblognorm/tree/8b92d01d5bcc7ca742382bc6c8f2d68462956af5): [construction](https://github.com/zbalkan/liblognorm/blob/8b92d01d5bcc7ca742382bc6c8f2d68462956af5/src/samp.c#L248-L379), [sharing](https://github.com/zbalkan/liblognorm/blob/8b92d01d5bcc7ca742382bc6c8f2d68462956af5/src/pdag.c#L824-L1009), [preparation](https://github.com/zbalkan/liblognorm/blob/8b92d01d5bcc7ca742382bc6c8f2d68462956af5/src/pdag.c#L350-L430), [traversal](https://github.com/zbalkan/liblognorm/blob/8b92d01d5bcc7ca742382bc6c8f2d68462956af5/src/pdag.c#L1630-L1728).
- Ordinary literal loading inserts bytes individually; explicit configured literal parsers can receive strings. The classical walker explores children before checking terminal acceptance, and supports partial custom-type matching. Zero consumption is possible in rest, char-sep and explicit empty literal parsers. Do not reproduce incidental endNode overwriting or impose the thesis's nonempty-motif invariant on Grok.
- [Gerhards, Efficient Normalization of IT Log Messages under Realtime Conditions (2016)](https://www.fernuni-hagen.de/mi/fakultaet/emeriti/docs/schiffmann/rainer_gerhards.pdf), section 6.3; [Miner, Pairing Strings to Their Most Specific Regular Expression Match Out of a Set of Regexps (2006)](https://www.csee.umbc.edu/wp-content/uploads/sites/659/2022/06/Miner-Pairing-Strings-RegExps.pdf).
- [Original ADR-0001](https://github.com/zbalkan/pdag/blob/ef1eda3d7bde0d5ab5c9ffc050e22a700dc76e1c/docs/adr/0001-deterministic-normalization.md) (historical; A08 supersedes its terminal-first policy).
