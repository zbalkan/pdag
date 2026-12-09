# ADR-0003 — PDAG architectural fidelity and research decisions

Status: accepted architectural direction and research decisions, owner approved
2026-12-08. Implementation and qualification are separate gates. ADR-0001
continues to govern the existing production runtime until a replacement is
qualified and explicitly accepted. ADR-0002 remains an alternative research
target, subject to the decisions below. Development is paused for the
architectural checkpoint; this record does not itself authorize a code
migration or claim that any outstanding experiment has passed.

## Purpose and reference authority

Build a deterministic log normalization engine using the fundamental
classical parse-DAG principles, with Grok as the source language. Replicate
the normalization architecture, not incidental C implementation behavior,
the entire liblognorm parser catalogue, or the Logstash event-processing API.

| Reference | Authority |
|---|---|
| [Gerhards, Efficient Normalization of IT Log Messages under Realtime Conditions (2016)](https://www.fernuni-hagen.de/mi/fakultaet/emeriti/docs/schiffmann/rainer_gerhards.pdf), section 6.3 | Foundational architecture and algorithms |
| [liblognorm v2.0.9](https://github.com/rsyslog/liblognorm/tree/3804548e3541747bde3e82a78d2c2dcd865296dd), distribution packages 2.0.9-1 | Normative executable classical reference within the specified common scope |
| [liblognorm upstream 8b92d01](https://github.com/rsyslog/liblognorm/tree/8b92d01d5bcc7ca742382bc6c8f2d68462956af5) | Contemporary comparison; 2.1 parser changes and optional TurboVM are separate research subjects |
| [Pinned Logstash Grok profile](../GROK-SPECIFICATION.md) | Source-language recognition and capture semantics, not normalization precedence or event mutation |
| [ADR-0001](0001-deterministic-normalization.md) | Accepted existing runtime contract and project-specific extraction/error policy |

The classical pilot in tests/procedural_pdag.py, production PCRE2 runtime
in src/, and experimental procedural Grok compiler in tests/pir_*.py are
distinct implementations. Evidence obtained for one must not be attributed
to another. In particular Sagan native comparisons are not Logstash
compatibility tests; Logstash raw-span comparisons are not combined-rule
liblognorm winner tests.

## Accepted fidelity decisions

| ID | Owner-approved decision | Status / constraint |
|---|---|---|
| FD01 | B — Preserve the original graph and traversal principles while supporting Grok semantics. | Architectural requirement; not strict liblognorm behavioral replication. |
| FD02 | B — Investigate reusable executable subgraphs with resumable results. | Approved experiment, not mandatory adoption. Compare against expanded and interned IR. Preserve committed atomic/possessive semantics and caller continuation order. |
| FD03 | B — Permit compiler-proven reconvergence at explicit alternative joins. | Approved direction, subject to proof and qualification. Do not merge unrelated graph states by equal descriptor values. General graph minimization remains deferred. |
| FD04 | B — Investigate sibling-local precedence. | Preferred research policy, conditional on qualification and explicit production acceptance. Existing registry-wide policy remains authoritative for production. |
| FD05 | B — Retain raw capture spans and defer conversion/materialization until complete syntactic candidate acceptance. | Accepted semantic direction for replacement research, including the deliberate change in timing of conversion-related resource errors. Existing runtime retains its current timing until migration. |
| FD06 | B — Construct shareable character prefixes and safely compress unbranched literal paths. | Accepted research construction target; only compress when topology, capture, terminal, ordering and context invariants permit it. |
| FD07 | Qualify Unicode code-point and UTF-8 byte-oriented representations before choosing. | Approved comparative investigation; no representation selected. ASCII remains a research subset. |
| FD08 | Defer backend selection pending comparative evidence. | No preselected PCRE2, procedural-only, or hybrid replacement. No automatic native fallback or production replacement authorized. |

FD04 does not approve the current provisional per-entrypoint preference
being copied onto every motif occurrence. Its relationship to motif-specific
overrides and prefix sharing requires explicit qualification. Retain proven
strict inclusion constraints, conservative UNKNOWN, deterministic ties and
prepared adjacency. Compare actual ambiguity winners; full-match inclusion
is not sufficient to infer contextual prefix dominance. Changes in winner
policy are not physical optimizations.

FD05 preserves the strict conversion domains, absent/empty distinction,
identical repeated assignments and conflicting assignment rejection of
ADR-0001. A syntactically impossible path need not convert its captures.
An invalid conversion or conflicting assignment on a complete candidate
rejects that candidate and permits continued search. A conversion resource
failure on a complete candidate propagates. Native and application resource
failures still propagate. This explicitly permits ordinary rejection where
the existing eager implementation previously exhausted its conversion
budget on an impossible path. It does not permit silently ignoring an
error on a complete candidate, raising resource limits to pass tests, or
asserting identical resource envelopes between execution models.

FD03 is narrower than general suffix minimization. A shared alternative
join requires equivalent continuation, compatible capture bindings and
scope, preserved acceptance identities, candidate ordering and context.
Reconvergence does not make an arbitrary failed-state cache sound.
Requalify cache eligibility independently or leave caching disabled in
the new implementation. FD02 likewise does not require disconnected
components or graph calls if descriptor interning is sufficient.

FD06 covers literal-only compatible paths, including shared prefixes of
different literal lengths. Character granularity must follow FD07;
do not split a Unicode code point or change byte/character offset
semantics. No compression across a terminal, competing branch,
extraction/commitment boundary, or unsafe shared-state boundary.

## Permanent invariants

| ID | Requirement |
|---|---|
| INV01 | A rooted, acyclic graph represents executable normalization paths. |
| INV02 | Compatible prefixes are shared. |
| INV03 | Parsing operations reside on transitions. |
| INV04 | Graph connectivity remains independent of descriptor equality. |
| INV05 | Terminal nodes may have outgoing transitions. |
| INV06 | Competing transitions have deterministic, prepared precedence. |
| INV07 | Execution is depth-first and continuation-sensitive. |
| INV08 | Failed continuations permit backtracking within the applicable commitment semantics. |
| INV09 | Only a complete, extraction-valid root path produces a record. |
| INV10 | Failed paths cannot contaminate successful extraction. |
| INV11 | Graph construction and runtime execution remain separate. |
| INV12 | Runtime work and resource exhaustion are explicitly bounded and distinguished. |
| INV13 | Physical optimization must preserve the accepted semantic contract. |

Component-local partial results are not root acceptance. Nullable motifs
are permitted; termination requires acyclic graph structure and bounded
component/IR execution, not a claim that all motifs consume input or that
all search is linear. Graph sharing and physical descriptor interning
are distinct: build-time dictionaries and immutable direct references are
the initial representation, not a guarantee of fewer transitions or
faster execution. No new runtime lookup, CSR, packed layout or general
result cache is required.

## Consolidated deviation register

| Concern | Classical liblognorm v2.0.9 | Project disposition |
|---|---|---|
| Source grammar and parsers | Version-2 rulebase, built-in parser catalogue and custom types | Grok definitions and base/complex compilation roles; classical parser pilot remains separate (FD01, A01). No privileged built-in type system in the Grok target. |
| Graph construction | Local parser/configuration equality, prefix reuse and explicit alternative joins | Canonical semantic keys and occurrence-specific targets; prefix tries initially, explicit safe joins permitted (GR01–GR03, FD03). |
| Descriptor ownership | Parser instances in node adjacency arrays | Immutable shared operations, independent bindings, targets and invocation state (GR01–GR04). |
| Reusable components | Named subgraphs and committed partial results | Expanded/interned IR currently; resumable executable components investigated (FD02). Do not reproduce incidental partial-terminal identity behavior. |
| Literal construction | Byte-by-byte insertion and safe path compaction | Shareable character prefixes and safe compaction in replacement target (FD06); current production/research implementations differ. |
| Terminal state | Flag, tags and rule location | Nonempty accepting identities, canonical deterministic selection; retain non-leaf terminals. |
| Parser candidates | Ordinary parser supplies one endpoint; custom types commit | Resumable ordered endpoints and capture alternatives where Grok semantics require; preserve explicit commitment (Q04, A05). |
| Terminal order | Children explored before terminal check, possible endNode overwrite | Child-first acceptance with successful identity preserved; no replication of incidental overwrite. |
| Priority | Built-in parser-specific numbers, user-assigned priority, qsort comparator | Verified inclusion and deterministic policy; registry-wide accepted baseline, sibling-local research (Q02, Q03, A04, FD04). No global whole-rule order guarantee. |
| Entrypoints | Rulebase rules and named custom types | Explicit independent selection of eligible roots (A06). |
| Extraction timing | Values produced by parsers, attached while successful recursion unwinds | Transactional captures; terminal-only conversion accepted research direction (FD05), current runtime remains eager. |
| Duplicate fields | Native JSON insertion operations; do not infer general duplicate-key semantics | Identical typed assignments idempotent, conflicting values/shapes rejected (Q05). No implicit overwrite or aggregation. |
| Field representation | JSON fields, special discard/flatten/unwrap names, parser-specific output | Explicit nested paths and strict conversion domains; no automatic equivalence to all liblognorm parser outputs or special field names. |
| Metadata and annotations | Tags, annotations, optional rule/original-message metadata | Sagan audit preserves native tags; public record-only API does not expose equivalent metadata. Outside current production scope. |
| Rejection and errors | Return codes and diagnostic unparsed/original data | None for ordinary rejection, typed exceptions for configuration/resource/engine errors (A07). |
| Character semantics | Byte-oriented C parsers | Classical ASCII pilot; Grok Unicode and encoding semantics require comparative qualification (FD07). |
| Resource control | Recursive walker with implementation-specific limits | Explicit compiler/runtime budgets, invocation-local state, conservative qualified failure reuse (A10, V09). Resource units are not interchangeable. |
| Execution backend | Classical recursive walker; later optional TurboVM | Existing PCRE2 continuations, research procedural IR/native regions; no replacement backend selected (FD08). |

No requirement to reproduce all historical parser quirks in the Grok
engine. For a classical fixture comparison, retain the pinned historical
parser semantics rather than silently substituting current parsers or
RFC validators. Do not conflate equivalent accepted language with
equivalent capture order, continuation behavior or extraction.

## Evidence at the architectural checkpoint

Assessment revision [406c371](https://github.com/zbalkan/pdag/tree/406c371228ba128173e689ee683b6e4f7381b0ee).
The existing accepted production baseline remains qualified in its
documented scope; the current research revision is not fully qualified.

[CI 48032597126, attempt 3](https://github.com/zbalkan/pdag/actions/runs/48032597126/attempts/3)
ran 217 discovery tests on each OS, with 216 passing and the same error
on each. The inventory parser rejects a reference hidden inside a
lexical island before the structural inventory test can examine the AST.
The intended executable lowering restriction and structural inventory
responsibility need separation; retain both contracts. Later integrated
and Logstash qualification stages were skipped. Do not count them as
passed.

The independent [Sagan job](https://github.com/zbalkan/pdag/actions/runs/48032597126/job/147404932758)
passed seven regression tests and three golden cases against the pinned
2.0.9-1 packages. All 196 original rules were audited without reported
native diagnostics; 138 had positive native matches. Across 409 candidate
subjects, 150 isolated procedural rules were compared (61,350 comparisons),
135 had positive agreement, 15 negative-only agreement; no discrepancy
or resource exhaustion was reported. The 46 unsupported procedural rules
remain in the native audit. Original combined rulebase emitted no
diagnostics, but combined winner equivalence is not qualified. Absence of
diagnostics is not proof every rule loaded correctly or accepts a message.
No exclusions are justified merely by unsupported pilot syntax or absence
of a witness. Source remains immutable.

## Research acceptance gates (on resumption)

| Decision | Required evidence before adoption |
|---|---|
| FD02 | Compare expanded/interned IR with executable component calls; ambiguous prefix, failed caller continuation, same-endpoint distinct captures, scope/commitment, nested components and bounded resource recovery. Measure additional structure and execution cost. Reject unnecessary machinery. |
| FD03 | Explicit alternative-join construction and independent non-reconvergent control; reject cross-path combinations, preserve terminal identities, ordering and capture/commitment state; qualify resource and cache implications. No arbitrary label merging. |
| FD04 | Independent local ordering certificate, strict-inclusion constraints, UNKNOWN and equivalent motifs, deterministic insertion permutations, unrelated-definition stability, motif preference scope, exact ambiguity winners against existing policy. Report intentional differences before migration. |
| FD05 | Complete and impossible candidate controls, invalid/conflicting conversion and resource limit cases, absent/empty/typed records, recovery, concurrent invocation isolation and original eager-versus-terminal timing counterexample. |
| FD06 | Character-prefix sharing and compressed/uncompressed exact records, identities and candidate order; prefix-terminals, branch points, captured literals, shared joins and context. Measure memory/build/runtime and keep compression simple. |
| FD07 | Pinned Logstash Unicode and encoding oracle, shorthand/property classes, boundaries, lookaround, case folding, original-subject offsets, capture slicing, malformed encoding and resource behavior. Compare code points and UTF-8 bytes with equivalent results. |
| FD08 | Native complete-expression, native-region, and procedural controls with equivalent ordinary outcomes; record policy/resource differences separately. Representative corpus and controlled scaling, memory, compilation, latency, throughput, complexity and portability. No predetermined winner. |

First restore the full cross-platform qualification baseline by resolving
the inventory/lowering regression, then resume outstanding PIR/REG gates
in the roadmap. Sagan combined-rule and named-component qualification
remain independent classical fidelity evidence, not mandatory full
liblognorm feature replication. Preserve existing source fixtures and
oracles. No production migration without a separate acceptance decision.

## Direct source references

- [Classical structures](https://github.com/rsyslog/liblognorm/blob/v2.0.9/src/pdag.h#L80-L143).
- [Literal loading and terminal construction](https://github.com/rsyslog/liblognorm/blob/v2.0.9/src/samp.c#L290-L379).
- [Local parser reuse and explicit alternatives](https://github.com/rsyslog/liblognorm/blob/v2.0.9/src/pdag.c#L835-L989).
- [Priority table](https://github.com/rsyslog/liblognorm/blob/v2.0.9/src/pdag.c#L70-L104),
  [assigned priority](https://github.com/rsyslog/liblognorm/blob/v2.0.9/src/pdag.c#L225-L278),
  [sorting and literal compaction](https://github.com/rsyslog/liblognorm/blob/v2.0.9/src/pdag.c#L340-L430).
- [Extraction](https://github.com/rsyslog/liblognorm/blob/v2.0.9/src/pdag.c#L1320-L1393),
  [custom parser calls](https://github.com/rsyslog/liblognorm/blob/v2.0.9/src/pdag.c#L1400-L1458),
  [classical traversal](https://github.com/rsyslog/liblognorm/blob/v2.0.9/src/pdag.c#L1536-L1620).
- [Upstream changelog](https://github.com/rsyslog/liblognorm/blob/8b92d01d5bcc7ca742382bc6c8f2d68462956af5/ChangeLog).
- [Production builder](https://github.com/zbalkan/pdag/blob/406c371/src/motif_graph_builder.py),
  [runtime](https://github.com/zbalkan/pdag/blob/406c371/src/normalization_graph.py),
  [procedural graph](https://github.com/zbalkan/pdag/blob/406c371/tests/pir_candidate_graph.py),
  [compiler](https://github.com/zbalkan/pdag/blob/406c371/tests/pir_compiled.py),
  [interning](https://github.com/zbalkan/pdag/blob/406c371/tests/pir_registry.py).

## Research disposition — 9 December 2026

[CI 48248119842](https://github.com/zbalkan/pdag/actions/runs/48248119842)
qualifies FD02/FD03 feasibility but does not support adoption of the
current executable component layouts. Interned IR consumes less retained
memory and work in tested workloads; no meaningful corpus join benefit.
The permitted architectural directions remain valid, but these prototypes
are rejected for production consideration. Retain their reproducible
research controls. Continue with the interned IR and explicit outer PDAG
baseline, qualified R03 continuation reuse, and FD06/FD04/FD05/FD07 gates.
No production migration or final backend selection is implied.
