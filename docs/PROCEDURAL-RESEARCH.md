# Procedural IR research (PIR)

Status: research only; ADR-0001 remains the accepted production contract. [ADR-0003](adr/0003-pdag-architectural-fidelity.md) records the approved fidelity invariants, deviation register and research decisions as of 2026-12-08; historical checkpoints below retain their original scope. Baseline c2b5d894405919f5787516f995eab785a2933482. The revised question is whether Grok can be a frontend for a compiled procedural PDAG, not whether a regex-backed dispatcher can be optimized. Preserve E01–E22 and both alternative branches as comparative controls.

## Phase I: procedural replication

PIR01–04 prototype: `tests/procedural_pdag.py`, `tests/research_procedural.py`. Independent byte-oriented ASCII pilot; imports only standard library and existing regex-independent extraction/resource helpers. No Grok parsing, regex execution, automatic specificity, new runtime dependencies or production changes. Primitive semantics based on [parser.c at 8b92d01](https://github.com/rsyslog/liblognorm/blob/8b92d01d5bcc7ca742382bc6c8f2d68462956af5/src/parser.c) (number, word, whitespace, IPv4, char-to, rest, literal) and [pdag.c](https://github.com/rsyslog/liblognorm/blob/8b92d01d5bcc7ca742382bc6c8f2d68462956af5/src/pdag.c) (priority table, compaction, custom type invocation, traversal). In particular word stops at ASCII SP, number is an unsigned maximal ASCII decimal run returned as text, IPv4 consumes at most three digits per octet and does not check the trailing boundary; char-to requires a nonempty prefix and a present delimiter. No alternative endpoints within these primitives. String-to deliberately excluded: separate implementation with multi-character delimiter quirks.

Project-specific deviations: deterministic ties (not C qsort tie behaviour), explicit internal rule identity, transactional conflict rejection, child-first terminal selection, first component prefix result committed to the caller, nested component fields or flattened assignments, ASCII only, bounded acyclic component nesting, explicit invocation and character-check budgets. A rest edge may consume zero bytes; outer acyclicity still guarantees progress through graph states. Do not equate this with every liblognorm behaviour, especially partial terminal identity, duplicate keys, diagnostics and resource limits.

| Gate | Experiment and evidence |
|---|---|
| PIR01 | Direct parser descriptors; per-character literal sharing; compressed/uncompressed graphs; insertion-order invariance; local priority and failed-path isolation. |
| PIR02 | Named component reuse, nested namespace, committed prefix selection, invalid/cyclic references; structural comparison against expanded definitions. |
| PIR03 | Primitive endpoint goldens at zero/nonzero offsets, live released liblognorm CLI comparison of common full-record scope on Linux. Record version and mismatches. Source revision and distribution runtime are distinct. |
| PIR04 | Sequential unshared same-primitive control vs literal trie vs compact trie, 1–1024 rules and 0/12/24 shared prefix characters. Disjoint format selectors, early/middle/late success and early/late rejection. Count calls, checks, candidates, backtracks, nodes; interleaved timing, no performance gates. |

Further gates: PIR05 parsed inventory, PIR06 Oniguruma/Joni oracle, PIR07 AST-to-IR reference evaluator, PIR08 procedural lowering coverage, PIR09 graph compilation, PIR10 precedence, PIR11 candidate enumeration, PIR12 safe optimization, PIR13 corpus, PIR14 comparative performance, PIR15 resource limits, PIR16 final assessment. Do not assume full regex support or make the IR a general regex VM. First establish Phase I fidelity and then measure actual frontend requirements.

Run PYTHONPATH=src python tests/research_procedural.py; Linux CI additionally installs distribution liblognorm-utils for the optional external reference. All existing tests remain unchanged. No claim of qualification until CI results inspected.

## PIR05–06: source-language investigation

Structural inventory parses Grok references, groups, nested classes, options, assertions, quantifier attachment and lexical islands directly from source without importing the production lexer. It accounts for every definition and propagates feature requirements through the dependency graph. This is not a complete Oniguruma grammar, native syntax validation or executable IR; ambiguous/unsupported constructs need independent qualification. Initial-fragment counts are structural candidates only, not verified lowering coverage. Unit tests cover lexical islands, reference metadata, dialect tokens and total accounting.

PIR06 adds independent Ruby/Onigmo and Joni Ruby-syntax probes on Linux with full-subject anchoring and UTF-8 byte capture spans, using distribution packages rather than production dependencies. Record actual versions/package revisions; Ruby/Onigmo is a derivative and not native Oniguruma. Joni probe is not actual Logstash integration. Record mismatches rather than suppress them; basic controls gate oracle integrity. Native Oniguruma and full Grok expansion/dialect inventory validation remain outstanding.

## Phase I initial evidence

Run 47699599730: Windows and macOS passed, Linux procedural unit tests and scaling passed; external comparison did not execute because the distribution CLI returned exit 1 for `-V`. Record installed package versions via dpkg-query instead. Do not waive the differential gate. Ubuntu 1024 rules / 24 shared literal characters: sequential 3590 calls, 90297 character checks, 2415.04 us/subject; uncompacted 166 calls, 169 checks, 29.71 us; compact 45 calls, 169 checks, 12.50 us. Five disjoint subjects. Component reuse at 128 rules: 277 vs 529 nodes, 18 vs 17 calls for selected subject. Shared-runner timings, not cross-language comparisons.

## PIR07–08 narrow semantic pilot

Run 47700010382 Windows inventory: 362/362 structurally parsed; 174 preliminary fragment candidates. Transitive requirements: greedy repetition 296, character class 262, choice 206, character property 168, assertion 134, negative lookbehind 114, negative lookahead 113, lazy repetition 103, atomic 94. Structural parsing is not native validation. The new isolated IR evaluator lowers ASCII character predicates, single-character greedy/lazy scans, ordered sequence/choice, reference expansion and occurrence-local captures. Compound repetitions (including optional captured groups), assertions, atomic groups and options are explicitly unsupported. No graph integration, no Unicode compatibility claim, no typed extraction or capture-history commitment. The pilot treats unnamed groups as nonextracting because capture dependencies are unsupported. It records construction coverage separately from validated behavior. Work budget counts candidate/character operations, not wall time. Goldens and exhaustive short-string controls; independent native differential remains outstanding. Do not equate ASCII class approximation with full dialect semantics.

## Qualification checkpoint — 2026-12-06

Run 47700285855 passed all three platforms, 167 discovery tests per OS and seven procedural tests per OS; Linux reran seven procedural tests and matched all 16 live liblognorm 2.0.9-1 records/rejections. This closes the initial PIR03 common-scope comparison, not complete liblognorm fidelity. Ruby 3.3.8 and distribution Joni agreed on all 20 dialect probes, including three unexpected rejections of non-ASCII shorthand/boundary expressions. Do not treat Unicode expectations as qualified; extend explicit-property and POSIX probes to distinguish character classification from transport/syntax effects. Run 47700671051 failed six IR assertions on Ubuntu/macOS because a successful single-character predicate returned its starting offset rather than the next offset. Correct that primitive, retain all failing tests, and add direct endpoint tests at zero/nonzero offsets. No change to graph, dialect profile or accepted production contract.

## PIR07.2 and PIR08.2 — Independent differential and marginal coverage

Run 47700886133 Ubuntu passed 174 discovery tests, seven procedural and seven IR tests, plus live liblognorm. Executable lowering succeeded for 145/362 definitions; first blockers: assertion 80, compound repetition 78, atomic 24, negative lookbehind 22, POSIX class 6, negative lookahead 2, lookbehind 2, options 2, brace literal 1. Both Ruby and Joni agreed on 27 probes, 24 expected outcomes and the same three shorthand Unicode disagreements. Explicit Unicode properties and POSIX class controls agreed with expectations; do not extend the ASCII IR based on assumptions about shorthand semantics.

New independent differential generates supported-fragment expressions and 100 ASCII subjects per expression (exact counts emitted by the harness), including empty, newline, NUL, control and competing capture assignments. Compare all raw byte capture slots to Joni. Any unexplained difference fails this qualification. The Java runner is a correctness oracle, not a benchmark. New marginal-coverage census collects transitive blockers and ranks single/pair/triple feature additions; estimates only, not qualified coverage. Do not select next semantic feature from first-failure counts alone. No runtime or grammar expansion in this increment.

## Logstash reference selection

See [Grok specification](GROK-SPECIFICATION.md). Owner selected Logstash as source-language authority. Run 47701280590 passed all platforms (174 discovery tests per OS); Ubuntu independent Joni matrix 521 patterns × 100 subjects = 52,100 comparisons, 6,517 matches, zero discrepancies. Marginal structural coverage: 145 baseline; compound repeat 174; assertion 155; both 193; compound repeat + lookaround 192; all three 249. Standalone Joni is not Logstash's actual configuration. Verify default options and released gem behavior before changing IR or adding features. Actual filter integration harness added, qualification pending.

## Approved research design — shared motif descriptors (2026-12-07)

Owner approved dictionary-backed motif references rather than deduplicating
graph paths solely because edge labels are equal. This selects the research
design; ADR-0001 remains the accepted production contract until replacement
is qualified and explicitly accepted.

- Preserve capture-free base and extraction-bearing complex definition roles.
  Entrypoint selection is independent of role; complex components may be reused.
- Parse definitions once, retain dependency references, resolve the selected
  Logstash dialect and effective option scopes, and lower reachable components.
- Intern immutable exact semantic descriptors using a build-time dictionary.
  Share parsing operations, predicates, literals and eligible reusable
  components, not occurrence-specific targets, capture bindings or priorities.
  Equality includes candidate order, effective options, context, commitment
  and capture layout where relevant. Equal recognized languages are not enough.
- Build a prefix trie with edges referencing shared descriptors. Preserve
  independent continuations, terminal acceptance identities and ordered DFS.
  Nonempty accepting metadata represents terminal status; terminal nodes
  need not be leaves. Do not merge unrelated graph states solely on labels.
- Compress eligible literal paths without crossing terminal or other semantic
  boundaries. Freeze the graph and descriptor registry. Compare direct
  immutable object references, integer-indexed tuple storage and dictionary
  lookup before selecting a physical runtime representation.
- Retain resumable ordered candidates for Grok components; the committed
  partial-result contract of the liblognorm prototype is not sufficient.
  No general suffix minimization, generalized memoization or new runtime
  dependency is required for this increment.

Evidence from run 47737480980: all three platforms passed. Inventory 171
base and 191 complex definitions; 87 and 58 respectively lowerable in the
old ASCII IR. Of 910 distinct dependency relationships, 786 target base
definitions and 124 target complex ones. 112 complex definitions are
referenced by other definitions. Counts are structural, not runtime
frequency. Actual Logstash 9.4.0 / Grok 4.4.4 probes confirm default dot
matches newline, scoped -m excludes it, tested non-ASCII shorthand classes
reject, explicit Unicode letter property accepts, absent capture is null
with keep_empty_captures, duplicate string captures produce an array and
numeric conversion can coerce prefixes or invalid text. Existing strict
project extraction policies are unchanged. The prior 52,100-case standalone
Joni matrix is not a Logstash-equivalence certificate.

| Gate | Exit evidence |
|---|---|
| REG01 | Record role counts and dependency relationships; complete for existing inventory, repeat after dialect correction. |
| REG02 / PIR07 | Qualify Logstash default/scoped options, lexical rules and raw capture semantics before expanding the IR; report base/complex lowering coverage separately. |
| REG03 / DS01 / DS04 | Compare expanded descriptors with shared exact semantic descriptors; prove no conflation of greedy/lazy, capture, context or option variants. |
| REG04 / DS03 | Build equivalent independent-path graphs with owned descriptors, direct shared object references, dictionary lookups and integer indices; compare exact outputs, graph counts, unique descriptors, build time, retained/peak memory and latency. Prebuild all controls outside timing. |
| REG05 / REG06 | Qualify candidate enumeration and context-proven single-endpoint specialization, including failed continuation, captures and resource semantics. |
| REG07 / PIR09 | Compile selected complex entrypoints and reusable complex components with explicit acceptance and shared base descriptors. Compare with independent IR evaluator and Logstash within common semantics. Include AXC/BXD cross-path rejection and AXY/BXY identity retention. |
| REG08 / PIR10 | Compare local precedence with existing global policy; do not silently change winners or compare all registry pairs by default. |
| REG09 / PIR13–16 | Evaluate real corpus, compilation/runtime work, memory, resource bounds and cross-platform correctness against existing controls; adopt only measured useful complexity. |

Character representation, capture rollback data structures, compound
repetition, assertions and optional automata experiments remain separate
research decisions. Sharing is not a guarantee of lower latency or fewer
transition attempts. No production migration is authorized by this entry.

## Graph representation and repeated edge values — design assessment (2026-12-07)

Basis: owner-supplied discussion *Optimizing Graphs with Common or Duplicate
Edge Values*, especially sections 1–2, 4–7, 8, 10 and 12–14. The discussion
distinguishes exact duplicate edges, parallel edges, repeated attributes
and repeated observations. Its dictionary-encoding and CSR examples motivate
representation experiments; its shortest-path and flow reductions do not
establish PDAG equivalence. External references in the supplied discussion
were not independently qualified for this assessment. The following
application to normalization is our design analysis, not a result reported
by that discussion.

### Decisions and boundaries

| ID | Decision | Status |
|---|---|---|
| GR01 | Intern exact immutable semantic descriptors in a build-time dictionary; edge occurrences reference descriptors. Share literals, character predicates, base motifs and eligible complex components. | Approved research design (REG03). |
| GR02 | Preserve graph connectivity, occurrence-specific capture bindings, continuation targets, local order and terminal identities. Equal edge values are not sufficient for graph-state merging. | Required invariant. |
| GR03 | Use dictionary-backed prefix construction, retain safe literal compression, and freeze ordered adjacency. Nonempty acceptance metadata encodes terminal status, including terminals with outgoing edges. | Approved research design. |
| GR04 | Compare direct object references, integer-indexed immutable tables and dictionary lookup using the same semantic descriptors and graph. Do not prescribe an additional runtime lookup when direct references suffice. | REG04 experiment, representation not selected. |
| GR05 | Compare flat adjacency and CSR with the existing tuple adjacency, independently of interning. | Proposed optional experiment; not an adoption decision. |
| GR06 | Investigate reuse of recognition candidates among outgoing occurrences of the same motif only if local order and resource semantics can be preserved. | Proposed optional experiment; no runtime cache or grouping yet. |
| GR07 | Retain exact suffix consolidation as a deferred graph-state optimization, requiring complete continuation and acceptance equivalence. | Deferred. |
| GR08 | Do not introduce shortest-path queues, weight aggregation, flow reductions, generalized component contraction or unrestricted dominance pruning. | Outside the current algorithm; revisit only with a specific normalization requirement. |

The distinction is between a reusable semantic descriptor and an edge
occurrence. A conceptual edge contains a motif reference, destination,
capture binding and precedence information (which may be implicit in frozen
adjacency order). A node contains ordered outgoing occurrences and accepting
rule identities. A descriptor contains the resolved operation and its
parameters, including ordered candidates, context and commitment where
applicable. Capture-bearing components also require occurrence-specific
binding/layout information. Keep only the metadata needed by the selected
representation; these are logical fields, not a mandatory object hierarchy.

The compiler's interning key is exact canonical semantic structure, not
pattern spelling, language equality or a hash value alone. Hash collisions
must be resolved by equality. Two equivalent character-class spellings can
share a descriptor; greedy and lazy scans cannot share a descriptor that
loses their different candidate order. Resolve Logstash options before
interning, including at reference call sites. References to the same
descriptor must not imply shared mutable invocation state, shared captures,
shared candidate cursors or cached match results.

A build-time dictionary can assign dense IDs and publish a tuple of descriptors,
or intern objects and store direct references. Python already stores object
references, so integer encoding is not inherently smaller or faster than
object sharing. Dictionary interning does not reduce edge or node counts,
nor necessarily parsing attempts. With E edges and M unique descriptors,
descriptor storage changes from O(E) copies to O(M) objects only when the
baseline actually owns duplicate descriptors; occurrence storage remains
O(E). Count reachable unique objects and measure allocation costs rather
than using hypothetical byte sizes as evidence.

### Semantic graph invariants and regression cases

The original liblognorm uses an explicit terminal flag and local parser
reuse: [pdag.h](https://github.com/rsyslog/liblognorm/blob/8b92d01d5bcc7ca742382bc6c8f2d68462956af5/src/pdag.h#L111-L117),
[ln_pdagAddParserInstance](https://github.com/rsyslog/liblognorm/blob/8b92d01d5bcc7ca742382bc6c8f2d68462956af5/src/pdag.c#L864-L889)
and [terminal acceptance](https://github.com/rsyslog/liblognorm/blob/8b92d01d5bcc7ca742382bc6c8f2d68462956af5/src/pdag.c#L1715-L1721).
The current research contract derives terminal status from accepting
metadata, retains full-subject root acceptance and permits component
endpoints to resume their caller. Do not infer the exact Grok component
terminal order from liblognorm's committed partial-match implementation.

| Fixture | Required result |
|---|---|
| AXC and BXD, common X descriptor | AXC and BXD succeed with their own identities; AXD and BXC reject. |
| AXY and BXY | Preserve the distinct accepted rule identities even if the suffix descriptor is shared. |
| A and AB | Both terminals retained; A's terminal is not compressed away. |
| Same parser with different field destinations/conversions | Recognition descriptor can be shared; extraction remains occurrence-specific. |
| Greedy/lazy and scoped option variants | Do not intern semantically distinct descriptors. |
| Competing paths, failed extraction and nullable transitions | Preserve ordered search, rollback, full consumption and error distinctions. |

Prefix consolidation is permitted when the complete transition semantics
and bindings are equivalent and the shared prefix preserves the current
rule precedence contract. Suffix-state minimization is not required by
descriptor sharing. Any future bottom-up structural minimization must
include ordered outgoing transition signatures, canonical destination IDs,
acceptance metadata and relevant path/commitment context; terminal equality
alone or language equality alone is insufficient.

### Optional physical-layout experiment (REG04.1 / GR05)

The current runtime control is immutable adjacency tuples. Compare it with
a flat tuple of edge records and, if justified, CSR using node offsets and
parallel edge arrays (target, motif reference and binding, with order
encoded by position). Terminal identities need a separate per-node table
or equivalent ranges. Preserve adjacency order exactly; sorting by motif ID
to improve locality is not permitted if it changes precedence. Validate
monotonic offsets, final offset equal to edge count, valid targets/IDs and
acceptance ranges. Compact primitive arrays must have checked integer
widths and be private/read-only by contract; Python array.array is mutable.
No mandatory native extension or new graph dependency.

CSR targets representation locality and memory, not fewer logical
transitions. Its expected O(V+E) graph storage does not include motif
programs, capture bindings or terminal payloads. Tuple-based CSR is not
automatically packed storage. Test graph construction and immutable
publication, exact equivalent traversal, memory and latency. A null result
is sufficient to retain the simpler adjacency implementation.

### Optional grouped execution experiment (REG06.1 / GR06)

Sharing a descriptor does not imply sharing its execution. Multiple
outgoing edges may use the same motif at the same input offset but have
different continuations and capture bindings. The current ordered DFS
contract tries one edge, then each of its ordered candidates with the
entire continuation, before moving to the next edge. Candidate-major
grouping across edges changes this contract.

Counterexample: two ordered edges use greedy [0-9]+ with suffixes
"23" (edge A) and "3" (edge B), respectively, on subject "123".
A is preferred. The common scanner yields endpoints 3, 2, 1.
Edge-major search finds A at endpoint 1. Candidate-major grouping
finds B at endpoint 2 first. Both can recognize the subject but the selected
rule and capture can differ. This is a mandatory regression if grouped
execution is attempted, not an already executed test.

A future experiment may reuse an ordered recognition stream while
preserving edge-major continuation order, using only eligible
context-independent recognition results. Do not conflate this with
failure memoization or general dominance pruning. Replaying a stream may
need buffering or recomputation; eager enumeration may also raise resource
errors for candidates that the ordinary search would never visit. Define
and test resource accounting, laziness, abort propagation, rollback,
commitment and same-endpoint capture alternatives before claiming
equivalence. State identified solely by (node, offset) is not in general
sufficient for failure reuse. Retain the ungrouped runtime if equivalence
or benefit is not demonstrated.

### Measurement and selection

Keep REG02 dialect correction as a prerequisite for executable descriptor
sharing, followed by REG03 and REG04. Treat REG04.1 and REG06.1 as
independent optional experiments, not blockers to the minimum viable
procedural architecture. Run the same prebuilt graphs and inputs across
representations, with construction timed separately, exact rule identity,
capture spans, typed output and failures checked before timing. Measure
unique descriptors, occurrence counts, graph nodes/edges, build time,
retained/peak allocation, transition/candidate counts, character checks
and latency. Use representative reachable rule families and synthetic
high-reuse/low-reuse controls; rotate timing order and report variability.
Do not infer runtime frequency from definition dependency counts. Existing
PCRE2, liblognorm and standalone semantic IR controls remain independent
comparison baselines in their qualified scopes.

Decision criterion: prefer the smallest correct implementation that
demonstrates useful structural or runtime benefit. Representation sharing
precedes semantic graph changes. No requirement to adopt CSR, grouped
execution, packed arrays, suffix minimization or other optimizations
without evidence.

## REG02 initial dialect correction

The isolated IR now defaults to Logstash dot-all semantics and resolves supported m/-m scopes, including inherited reference options and restoration at group boundaries. Other options and unscoped option changes at alternation boundaries remain explicitly unsupported. The old standalone Joni matrix explicitly uses its original non-dot-all profile. New Linux actual jls-grok raw-span matrix runs inside the pinned Logstash distribution via the Ruby filter, asserts installed jls-grok/JRuby versions, compiles each expression once and compares recognition and every ASCII capture span, including reference option probes. This is separate from filter event extraction/coercion. Report capture-based lowering coverage by role. Qualification pending; full lexical grammar, Unicode, i/x, and extraction-policy differences remain outstanding. No production changes.

## REG03 initial structural interning pilot

`tests/pir_registry.py` introduces a separate InterningLowerer while preserving the expanded evaluator. A build-time dictionary interns exact immediate semantic keys (kind, immutable value and canonical child IDs); strong references prevent object-ID reuse. It caches parsed definitions but retains occurrence traversal, capture allocation and existing depth/size checks. This is object sharing within one root compilation, not a global compiled component cache, graph integration, runtime result cache, or proof of lower compilation work. Unreachable intermediate descriptors may remain in the construction pool; report reachable and total pool counts separately. Unit regressions cover shared predicates and distinct greedy/lazy/scoped variants, occurrence-local extraction and repeated complex references, diamond sharing, cycle/unsupported rejection and the same generated ASCII matrix against the expanded evaluator. Inventory reports logical operations and unique retained descriptors by role; do not infer bytes or speed from object counts. Qualification pending, dependent on REG02 correctness. REG04 physical-layout/memory experiments and executable graph compilation remain outstanding.

## REG02/03 qualification checkpoint and REG04 control

Runs [47781564595](https://github.com/zbalkan/pdag/actions/runs/47781564595)
and [47781822886](https://github.com/zbalkan/pdag/actions/runs/47781822886)
passed Linux, Windows and macOS. Ubuntu discovery counts 175 and 181.
Both runs matched 52,100 standalone Joni and 54,693 actual jls-grok
raw-span comparisons (531 patterns, 103 subjects, zero discrepancies);
verified installed jls-grok 0.11.5 and JRuby 10.0.5.0. This qualifies the
tested fragment including m/-m, not the full lexical grammar or Unicode.
Coverage remains 145/362 (87/171 base, 58/191 complex). REG03 reachable
operation objects, summed per independently lowered definition: 4640
expanded vs 2560 interned (44.8% reduction), base 2019 vs 1076, complex
2621 vs 1484; total construction-pool entries 2685, including 125
unreachable intermediate objects. No cross-entrypoint sharing claim,
and object counts are not measured memory or throughput.

REG04 initial physical-layout control: tests/test_pir_layout.py compares
owned descriptor copies, direct shared object references, dense tuple
indices and read-only dictionary lookups using the identical compact
Phase I procedural graph. The descriptor contains kind and argument;
binding and target stay on the edge. All variants use the same endpoint
and materialization functions, ordered DFS and work accounting. Compare
exact rule identity, records, rejection and Work counters against
ProceduralPDAG, including independent paths, terminal retention, distinct
bindings, failed extraction and budget recovery. Benchmarks use basic
liblognorm-compatible fixtures and synthetic 8/128/1024-rule repeated
motif and literal cohorts. Measure incremental retained/peak traced
Python allocations after input graph construction, not total process RSS
or unique payload bytes; separately measure untraced layout construction
and traversal on prebuilt layouts, seven rotated rounds with samples.
No latency gate. This is deliberately a deterministic-primitive
representation control, not full Grok graph compilation or REG04
closure. Repeat with actual Grok IR components after integration;
CSR and grouped execution remain optional. Qualification pending.

## REG04 physical-layout results and REG05 candidate graph pilot

[Run 47785082427](https://github.com/zbalkan/pdag/actions/runs/47785082427)
passed all three platforms, 184 discovery tests per OS and the 54,693-case
Logstash differential. All four layouts preserve exact Phase I results and
work counters. At 1024 high-reuse rules, 7283 edges refer to 24 unique
descriptors; retained incremental traced allocations (bytes) are owned
1299880, direct 894688, indexed 894920, dictionary 895944 on every OS.
At 1024 low-reuse rules (1139 edges, 1035 descriptors), owned 169432 vs
direct 221508 bytes. Small canonical graph owned 4976 vs direct 6040.
Thus interning is useful with reuse but not universally smaller; these
measurements exclude the prebuilt input graph and shared payload objects.
Linux 1024 high-reuse latency medians (us) owned 8.33, direct 8.23,
indexed 8.38, dictionary 8.51; Windows 17.47/13.36/14.31/15.14;
macOS 10.85/17.98/11.18/11.33. No consistent latency superiority.
Use direct immutable object references and build-time dictionary interning
as the initial research representation, on simplicity grounds; repeat
with integrated Grok IR before final adoption. No runtime dictionary,
CSR, packed arrays or result cache required.

REG05 pilot (tests/pir_candidate_graph.py): explicit motif paths referencing
immutable IR operations, prefix sharing by exact object identity and
explicit priority, frozen ordered adjacency and accepting identities.
Provisional local order is ascending supplied priority then canonical
rule-name insertion order; not a new inferred specificity policy.
Single-rule controls decompose only the outer sequence; capture and choice
composites retain their internal candidate ordering. Explicit DFS frames
resume the existing IR candidate generators after failed continuations;
component prefix matches can be enumerated without committing. A single
invocation-local budget charges edge entry, IR work and terminal yields;
counts are not identical to the independent IR or production budget.
Raw capture occurrences only, no typed materialization, conflict policy,
automatic decomposition, literal compaction, arbitrary graph-component
calls or full source-language coverage. Preserve terminal acceptance after
outgoing candidates. Tests include independent paths, distinct identities,
shared descriptor/capture bindings, edge-major vs candidate-major witness,
same-endpoint alternative captures, partial terminals, empty matches,
budget recovery, exhaustive candidate stream and the generated single-rule
matrix. Qualification pending; REG05 not closed. REG06 contextual
specialization and REG07 automatic compilation remain separate.

## REG05 qualification and REG06–08 integrated prototype

Run [47829286618](https://github.com/zbalkan/pdag/actions/runs/47829286618)
passed all three platforms, 191 discovery tests per OS and 54,693
Logstash raw-span comparisons with zero discrepancies. REG05 graph
continuations pass the explicit-path scope.

REG06 adds an opt-in occurrence-local single-endpoint specialization
for greedy scans followed only by mandatory disjoint one-character
predicates. The successor must be nonterminal. Keep the shared
descriptor, graph topology and outgoing order unchanged; never
specialize a shared edge when any continuation overlaps or is unknown.
The optimization skips futile endpoints and thus can change resource
exhaustion timing; default is disabled. Compare successful records and
ordinary rejection under adequate budgets, report work separately.

REG07 adds tests/pir_compiled.py, compiling explicit reachable
entrypoints with one interning pool, rule-local capture slots, conservative
outer-sequence decomposition, immutable graph and terminal typed
materialization. It reuses existing project field-path and conversion
helpers (these import PCRE2 but do not execute PCRE2 regex matching in
the prototype). Conversion is deferred to terminal candidates; existing
production conversion/resource timing is not established equivalent.
No unsupported-feature fallback or production replacement.

REG08 adds an optional local order certificate: strict character-set
inclusion at identical consumption bounds, with a nonempty strict
witness; other relations remain unknown. Topologically order siblings
and apply explicit preference then canonical insertion order among
eligible edges. Compare with the existing default order, preserve
determinism under entrypoint permutation. This is a limited experimental
policy, not a replacement for accepted global ranking.

Unit tests exercise shared branches, scanner specialization,
resource recovery, typed conversion, conflicts, continuation, local
precedence and an independently expanded single-rule control.
Qualification pending. Full grammar, representative corpus integration
and comprehensive comparative qualification remain open.

## PIR07 extension for measured grammar blockers

Extend the shared/reference IR with optional compound repetition
(maximum one, preserving participating/absent captures), nonnullable
capture-free compound repetition using explicit frames, ASCII
whole-subject/line/word assertions, atomic commitment and simple
possessive quantifiers. Reject nullable loops and capture-bearing
compound repetitions beyond one; do not infer repeated-capture history.
Reject unqualified braced quantifier suffixes (Ruby exact-count '?'
and braced '+' are not necessarily PCRE greediness modifiers).
Lookaround, Unicode and remaining lexical options are still unsupported.
Expand both actual Logstash and standalone Joni matrices via the shared
matrix generator, with assertion, repetition and commitment probes.
These are narrowly scoped semantic extensions rather than a general
regex VM. Existing historical structural blocker estimates are not
updated executable coverage; the lowering census is authoritative.
Qualification pending.

## REG09 integrated qualification harness

Add tests/pir_integrated_qualification.py: exact typed per-rule comparison
against independently expanded IR; canonical thesis-derived fixture
eligibility and expected selected-rule records within supported ASCII
scope; full fixture groups and unsupported rules explicitly counted.
The fixture's production ranking is not assumed to be the new local
policy. Require unique eligible winners and report policy differences;
preserve load-order determinism and specialization equivalence.
Reuse the existing Zeek/Bro family fixture, explicitly reporting
unsupported entrypoints and unexecuted non-ASCII cases. Generate
bounded synthetic witnesses for each lowerable bundled definition;
do not infer corpus recall or Logstash equivalence from synthetic IR
comparisons. Compare graph and sequential prebuilt IR on selector-
disjoint synthetic log formats, record memory and build cost separately,
no throughput gate. The simple independent control computes capture
bindings per invocation; do not use its timing as an optimized
whole-rule or native PCRE2 benchmark. Also compare integrated graph
raw spans to the independent IR in the actual Logstash matrix before
running the pinned oracle. All new evidence pending CI. This is the
first end-to-end bounded qualification, not closure of full REG09,
PIR13–16, or production adoption.

Run 47897932829 (CI #110) failed on all three platforms during the
expanded matrix. New possessive lowering constructed a scan/repeat
descriptor inside a commit wrapper without passing the child through
the interning pool, causing KeyError in the canonical child-ID key.
Correct the construction boundary with one Lowerer.make factory
overridden by InterningLowerer; every constructed operation, including
compiler-generated intermediate children, now goes through the pool.
Add a direct shared-commit/child regression and retain the failing
matrix cases. Do not waive this gate. Also precompute independent
benchmark capture bindings, as with the graph, and label the old
structural opportunities report as a legacy-fragment estimate.

## Released-gem and bundled-corpus audit

Add tests/pir_native_corpus.py, running the pinned Logstash distribution
with actual jls-grok/JRuby version checks. For each structurally lowerable
bundled definition, register its dependency closure, execute the original
source and compare raw named capture spans on bounded synthetic witnesses.
Exclude unnamed capture slots from this named-only comparison; do not
compare filter-level typed coercion. Account for all 362 definitions and
report native compile errors and differing rules separately, with sample
subjects. The audit includes previously unqualified syntax; mismatches
remain blockers to broader compatibility, never counted as qualified.
The supported-fragment generated matrix still fails on any mismatch.
Additional exploratory lexical probes record the actual installed gem's
compile source location, reference regexp if exposed, options/encoding,
inline and escaped references, identifiers, native group syntax,
unknown conversions, repeated/duplicate captures, braced quantifiers,
class escapes and Unicode. Do not silently adopt new source or extraction
semantics from the observations.

Run 47897437746 (CI #109) independently passed all three platforms,
198 discovery tests per OS and the prior 54,693-case Logstash matrix.
CI #111 inherited the generated-child interning failure of #110.
The factory correction and integrated/extended qualification remain
pending. Production remains unchanged.

## REG03/07 capture-free compiled-definition registry

InterningLowerer now keeps a build-time dictionary keyed by definition
name and effective multiline option, reusing compiled capture-free
definitions across all selected entrypoints of the same compilation.
Successful entries retain logical lowering cost and maximum reference
depth. Cached calls charge the original expanded-node budget and check
the remaining reference depth; the definition namespace is immutable.
Capture-bearing definitions retain occurrence-local slot allocation,
while their capture-free children can still be shared. No runtime
dictionary, mutable candidate state or result cache is introduced.
Tests compare expanded vs cached descriptors, logical budgets, option
variants and capture numbering, including a cached 64-level dependency
that must reject when reached through an additional reference. Report
base variants and cache hits in the integrated benchmark. This
eliminates repeated lowering of eligible definitions, not the logical
expansion limit or all work of capture-bearing components. Qualification
pending.

## PIR07 context extension driven by representative family blockers

CI #112 macOS completed successfully with 200 discovery tests and
integrated qualification. Before context extension, lowering reached
206/362 (131/171 base, 75/191 complex); 1888 synthetic comparisons,
771 accepts, no reported differences. Canonical fixture groups pass
within supported scope (one lookbehind rule and two Unicode subjects
remain excluded). All eight Zeek/Bro entrypoints are blocked by
negative lookbehind, so no real-family cases were executed. This is
a measured coverage blocker, not a passed family gate.

Add capture-free lookahead and conservative fixed-width capture-free
lookbehind (original subject, current offset; no nested contextual
assertions in the lookbehind width proof). Positive/negative outcomes
are zero-width. Reject variable-width and capture-bearing lookaround
rather than invent capture or dialect semantics. Extend native
differential matrices and explicit tests. Broad corpus and family
harnesses now account for resource-exhausted cases separately; they
are not rejections or equivalent qualified outputs. Canonical and
generated supported-fragment strict controls still fail on unexpected
exhaustion. No increase to the work budget. Qualification pending.


## REG09 independent family differential and dependency audit

CI #113 (47898933881) and #114 (47899202342) passed all three platforms.
The Linux #114 job ran 202 discovery tests and the pinned jls-grok 0.11.5 /
JRuby 10.0.5.0 audit compared 1888 synthetic subjects across 206 lowered
definitions, with zero observed mismatches or native compile errors.
All 156 unlowered definitions remain outside that result. The eight family
entrypoints were still blocked by negative lookbehind in #114. The
subsequent lookaround revision 5c519f2 is separately queued in #115.

Extend the existing integrated harness with an independent, per-rule
PCRE2 whole-expression extraction-valid oracle on the 50 family fixtures.
Report unsupported entrypoints, non-ASCII exclusions, procedural resource
failures, exact typed-record differences and per-rule comparison counts.
Do not compare selected winners across different precedence policies or
treat zero comparisons as qualified. Keep the existing independent-IR
control. This is diagnostic evidence, not a new strict compatibility gate;
review any differences before deciding the target semantics.

Emit a dependency-aware blocker report from the current executable census:
first reported diagnostics, unsupported structural dependency frontier,
transitive affected unsupported definitions and affected family entrypoints.
Rank by family reach then total affected definitions. A frontier dependency
is not necessarily the sole cause; effective options, extraction and other
unvisited constructs may expose additional blockers. Do not equate
structural reach with guaranteed additional coverage. Add a synthetic
frontier regression. No production changes, new dependencies, grammar
extensions or budget increases. Qualification pending.


## Scoped ASCII character-class and lexical corrections

The #114 native lexical audit established that jls-grok accepts class
backspace (not a word boundary) and rejects Python-style named captures
and braced hexadecimal escapes. Correct those explicit discrepancies;
retain the existing ASCII-only subject contract. Add the positive POSIX
alnum predicate required by UNIXPATH (and its dependent PATH/Bacula
definitions), using the existing nested class union representation.
Do not implement other POSIX classes, Unicode, or class intersection
in this change. Local Ruby 3.3.8 probes confirmed the complete ASCII
membership of the two relevant class forms and class backspace, as
well as the two invalid syntaxes; pinned Joni/Logstash qualification
remains mandatory. Expand exhaustive ASCII unit checks and the shared
native differential matrix with the actual UNIXPATH form. Do not claim
additional executable coverage before the census. No production changes.


## CR02–CR06 correctness review corrections

Retain the REG05 edge-major traversal and raw capture order, but use an
invocation-local list and frame checkpoints in graph traversal and IR
sequence evaluation. Roll back on exhaustion or before trying the next
candidate; expose only immutable tuple snapshots at yields. Flat paths
with n capture occurrences no longer retain n distinct prefix tuples.
Nested composites and yielded candidate snapshots still have costs.
No work-budget change; resource and candidate ordering regressions and
a traced runtime allocation scaling control (1024/2048 captures) are
included.

Reject any textual Grok reference opener not consumed as an ordinary
reference atom. This conservative policy includes class/comment/escape
contexts; do not pretend that regex-first parsing implements textual
Grok expansion in these contexts. The actual pinned native lexical
audit now probes these cases, including double escaping. No new
expansion semantics are inferred before those observations.

Bound combined lowering nesting at 160 active AST lowering frames,
in addition to existing per-definition syntax, reference-depth and
expanded-node limits. The compiled-definition cache records relative
maximum lowering height and enforces the same limit on hits.
Convert interpreter recursion during lowering to explicit Unsupported;
test uncached and prewarmed combined-depth rejection and recovery.
This is a research compiler bound, not an unrestricted regex VM.

Classify only Unsupported as an expected lowering rejection in the
integrated census; convert invalid extraction fields at their precise
validation boundary and let unexpected ValueError propagate.
Report native-compiled definitions and per-definition positive,
negative and discrepant comparisons separately; the zero-discrepancy
count is split into positive-agreement and negative-only definitions.
A rule whose witness never matches is not positively qualified.
The dependency frontier remains structural prioritisation, not a
guarantee of additional executable coverage. No new optimisation,
production change, dependency or budget increase. Qualification pending.


The public candidate-stream boundary also translates a host
RecursionError into NormalizationResourceError, including for directly
constructed IR outside the compiler bound. Internal recursion uses the
same evaluator without adding wrapper frames or charging extra work.
Add a bounded stack-limit regression and post-error recovery check.
The integrated qualification script now actually runs its existing
unittest class before the family/census/benchmark sequence; the class
was previously defined but not executed by either discovery or the
script's main block. Native coverage classification has a separate
discovery regression for positive, negative-only, discrepant and
zero-comparison rows. All evidence is pending CI.


## Sagan v2 source fixture

Import the original Sagan normalization.rulebase at the revision and blob
recorded in tests/fixtures/sagan/manifest.json. Pin the existing classical
liblognorm reference to 2.0.9-1 rather than installing an unspecified
Ubuntu version. Separate the native corpus audit into an independent Linux
CI job. All 196 source rules remain intact. Qualify per-rule native
recognition and original combined behaviour, and compare the Phase I
single-endpoint pilot only for explicitly supported grammar. Exclusions
must be source-line keyed and evidence-backed; no permanent exclusions
or complete compatibility claims before execution. See fixture README.

Sagan adapter extension is based on the pinned v2.0.9 parser.c and
samp.c, not the current upstream implementation. Add seven bounded
single-endpoint parser candidates, literal percent and tag handling,
with focused source-derived regressions. Preserve historical quoted-string
quotes and distinguish char-sep from char-to. Keep IPv6 out of this
extension: the native scanner is not an ordinary RFC address validator.
Native execution remains blocked; no exclusions or new oracle-generated
goldens are asserted without that evidence.

## Architectural checkpoint — 2026-12-08

Native Sagan execution has since succeeded in CI 48032597126 attempt 3.
See ADR-0003 for the exact results, isolated-rule scope, outstanding
inventory/lowering failure and approved FD01–FD08 decisions. Earlier
statements about blocked native execution describe prior checkpoints.
Terminal-only conversion is accepted for replacement research (FD05);
sibling-local precedence remains conditional (FD04). Reusable components,
explicit alternative joins, safe literal compression and Unicode
representation comparisons are approved research directions, not completed
implementations. Backend selection is deferred. No fixture exclusions or
production changes were made at this architectural checkpoint.

## Resumption: inventory and executable lowering boundary

Separate structural parsing from executable dialect restrictions. The
inventory retains lexical islands; lowering rejects source reference
openers not represented by ordinary reference atoms, including transitively
referenced definitions. Both independent and interning lowerers use the
same validation boundary. Keep the original lexical-island assertion;
verify exact contextual offsets, repeated/transitive rejection and recovery.
No broader Grok expansion support is claimed. This is the correction for
CI 48032597126 attempt 3; full requalification remains pending.

## R03 — observed resource amplification (2026-12-08)

CI 48051525919 at 769bb18 passed all four jobs, 217 discovery tests per OS,
61,803 Logstash matrix comparisons without discrepancies, and 2,816 native
corpus comparisons across 300 positively agreeing definitions. 305/362
lowered; five definitions exhausted work during witness evaluation. All
eight Zeek/Bro entrypoints lower; 47/50 integrated subjects checked, two
non-ASCII and one resource-limited. Independent PCRE2 family comparison
383 pairs, zero ordinary discrepancies, one resource outcome divergence.
Sagan repeated 61,350 isolated comparisons without discrepancies.

Pin the seven actual integrated corpus exhaustion inputs and the family
case identity. Compare owned IR, interned IR, ordinary graph and optional
specialized graph under identical existing 100,000-work limits. Report
operation entries, yields, repeated descriptor/offset visits and distinct
states, plus controlled ambiguous rejection scaling. Instrumentation is
single-threaded and diagnostic only, not a timing benchmark. A repeated
operation/offset is not necessarily a repeated continuation state or a
safe cache key. No cache, pruning, budget increase, grammar expansion or
production changes in this increment. Use the resulting evidence to
choose the smallest justified FD02/FD03 experiment. Qualification pending.

R03 results: CI 48074555652 at 1099061 passed all four jobs and 220 discovery
 tests per platform. All eight fixed inputs exhausted all four variants.
Ordinary graph repeated descriptor/offset visits ranged 29,160–58,430;
ZEEK_HTTP peak visits to one pair 5,711; ZEEK_FILES 58,430 repeated versus
253 distinct pairs. Identical counts across OS. Interning preserves work,
not execution reuse. For (?:a|aa)+b with rejecting suffix, IR work at
4/8/12/16 characters was 145/1075/7450/51145; graph 156/1162/8058/55324;
both exhausted at 20. This is ambiguity inside a motif, not evidence that
additional outer graph structure will eliminate the work.

R03.4: isolated repetition continuation experiment. Only capture-free
positive-width children qualify. Within one repeat invocation, completed
states are keyed by offset and exact count for finite bounds, or count
saturated at minimum for unbounded repetitions. Revisiting a completed
state can only repeat previously emitted endpoints; preserve first
occurrence order, not multiplicity. Commitment, greedy/lazy order and
finite counts must remain intact. Charge lookup work, cap completed
states at 4096 per invocation, stop inserting at saturation; no global
cache or budget increase. This changes candidate multiplicity and
resource timing, so it is an experimental control, not a change to
ADR-0001 or the existing IR reference. Compare ordered distinct streams
exhaustively on small subjects at all offsets, saturation, capture and
commitment controls, the eight pinned inputs and scaling to 128. Compare
ordinary exact records where both executions complete; recovered resource
cases require independent oracle confirmation before qualification. No
claim of resolving sequence-level ambiguity or full resource safety.

R03.4 qualified in CI 48092427613 at 6ffdb09: all four jobs passed,
223 discovery tests per OS. The eight pinned corpus inputs still exhaust
both IR and graph with repetition collapse. Controlled graph work at
4/8/12/16/20/32/64/128 characters is 73/137/201/265/329/521/1033/2057;
original exhausts from 20. Preserve as a comparative control only.

R03.5 investigates syntactically failed sequence suffixes and graph
continuations. A state may be cached only after exhaustive exploration
with zero raw candidates; incoming captures do not affect recognition
in this IR subset. Never cache a yielded candidate that a caller or
conversion rejects, or publish a resource failure. Key sequence state
by occurrence index and offset inside one sequence invocation, graph
state by node and offset inside one graph invocation. Cap each table at
4096 entries; charge lookup work; no budget increase. Preserve exact
ordered candidate stream including multiplicity in sequence-only variant;
combined repetition variant retains the earlier distinct-stream contract.
Compare all eight pinned subjects against independent PCRE2 exact typed
records for every completed variant, and retain resource outcomes. This
is not Logstash dialect qualification; any recovered case needs pinned
Grok raw-span verification before adoption. Tests cover partial matches,
nonzero offsets, capture conflicts, commitment, saturation and controlled
ambiguous failed suffix. All changes isolated in tests; no production
migration or general cache selected. Qualification pending.

CI 48104519884 failed in the standalone sequence experiment because the
independent PCRE2 NOOPT terminal-callout oracle itself exceeded its match
limit. Discovery tests passed on Linux (227); Sagan job passed. Correct
only the diagnostic boundary: known native resource exceptions remain
inconclusive, never ordinary rejection, and unexpected errors propagate.
Execute every procedural variant even when the oracle exhausts, compare
completed variants mutually and against completed native outcomes, and
report per-case native comparison eligibility. No resource limits changed.
Recovered cases without a completed independent oracle remain unqualified.

CI 48117246205 at 926e0e1 passed all four jobs. Sequence-only and combined
variants recover all eight pinned inputs as ordinary rejection; seven
agree with PCRE2, third CloudFront input (178 bytes) remains inconclusive
because the independent native match limit is exceeded. Sequence work:
40683/22367/56839/3546/15725/20605/867/2070; combined:
41729/24382/58979/3576/15670/16875/868/2071. Sequence-only is the primary
research candidate, repetition collapse remains a separate control.
R03.6 adds pinned released Grok raw-span comparisons for all eight exact
inputs, one subject per request. Compare syntactic spans independently
of typed conversion. Native errors and procedural exhaustion are
inconclusive, not agreements. Fail on completed disagreement, report
all outcomes; no budget increases or production changes. Pending CI.

CI 48150055490 at 3f36cd7 passed all four jobs. The pinned Grok oracle
rejected all eight exact inputs; the sequence-only whole-expression IR
completed two (CloudFront 77 bytes and ZEEK_HTTP), both agreeing, and
exhausted six. Prior graph-based typed comparisons recovered all eight.
Do not conflate these execution boundaries. Extend the same released
Grok comparison to the first syntactic graph root acceptance, including
raw slots rather than typed records, using both sequence and graph
failure reuse. Report each variant separately, retaining inconclusive
outcomes. A repeated conflicting capture is a syntactic match even if
materialization rejects it. No change to production or resource limits.

## FD02 — executable component feasibility control

R03.7 CI 48181912792 was still running when this independent structural
experiment began. Do not mark the resource oracle qualified before reading
its results. FD02 compares expanded component occurrences with shared
immutable executable component graphs over the same interned IR. Factor
capture-free sequence and ordered choice descriptors into separate acyclic
components, retaining opaque capture, assertion, repetition and commitment
boundaries. Callers resume partial component results after failed
continuations. No global cache, reconvergent join or source compiler
replacement. Shared component identity does not share invocation cursors.
One work budget and explicit 64-level component depth bound; resource
outcomes are not assumed equivalent to existing IR. Exact candidate streams
including multiplicity, at all offsets on small inputs, plus capture scope,
nullable branches, commitment, recovery and interleaved invocation tests.
Measure component/node/edge counts and work/timing on selector-disjoint
repeated complex definitions at 1/8/32/128 occurrences. This is a bounded
post-lowering synthetic feasibility control, not a source-level solution
or representative corpus performance qualification. No production changes.

CI 48182602336 at 00e931d passed all four jobs, 234 discovery tests per OS.
Direct released Grok graph comparison: eight of eight rejection agreements;
whole-expression IR with sequence reuse completes two and exhausts six.
R03 closes for the eight pinned cases only; no production adoption.
FD02 shared component nodes at 1/8/32/128 occurrences: 24/31/55/151,
expanded 24/178/706/2818. Identical work across both layouts and OS;
128-occurrence median latency in microseconds expanded/shared:
Linux 1875.3/1818.8, Windows 3452.7/3150.1, macOS 1582.1/1560.7.
Structural benefit relative to expanded components does not establish
benefit over existing interned IR. Retain provisional experiment only.

## FD03 — explicit alternative exits and stronger FD02 control

Join only terminal exits of a capture-free choice component, whose
alternatives already have the same continuation. Keep branch order,
duplicate candidates, opaque commitment/capture boundaries and all
caller continuations. No arbitrary state merging, prefix factoring or
failure cache. Compare exact ordered streams, nonzero offsets, duplicate
alternatives and cross-path rejection. Compare existing interned IR,
shared separate-exit components and shared joined components, including
retained and peak traced Python allocations from complete compilation,
work and uninstrumented execution timing. Use the existing synthetic
scale and eight Zeek/Bro definitions with bounded synthetic witnesses.
Build timing is instrumented and not a clean latency benchmark. Resource
outcomes are explicit, not ordinary rejection. No final backend choice.
Qualification pending.

CI 48246312035 failed identically on all three platforms: 236/237
passed, test_join_retains_duplicate_occurrences expected two total
nodes but observed four. The joined choice has two local nodes; its
shared branch sequence contributes two more. Correct the structural
assertion to inspect root-local exits, preserve both ordered edges,
verify exactly one node reduction versus the separate-exit control,
and compare both complete streams against the independent IR, including
duplicate occurrences. No executable algorithm or resource limit changed.
Remove unused imports and clarify the choice-exit comment. FD03 benchmark
was not reached; qualification pending.

## FD02/FD03 disposition and FD06 qualification

CI 48248119842 at f67c131 passed all four jobs (237 tests per OS).
At 128 references, retained traced allocations for interned IR,
shared separate-exit components and joined components were respectively
7422/34734/34526 bytes on all OS. Median microseconds Linux
796.1/1749.3/1713.9; Windows 1686/3195.9/3202.4; macOS
1065.8/2404.6/4186.9. Work for acceptance 1667/2820/2820; for
rejected suffix 2947/4611/4611. All eight Zeek/Bro roots have only
one component and no join benefit. 63/64 ordinary comparisons agree;
one resource case in each representation. Reject these component
implementations for production consideration, not all conceivable
component designs. Preserve evidence and tests. Retain interned IR,
outer PDAG and R03 failure reuse as research baseline, not a production
migration or final FD08 decision.

FD06 compresses only consecutive singleton predicates across
nonaccepting, single-successor, singly referenced nodes, after ordering.
Preserve sibling order, raw candidate multiplicity and identities.
No capture, assertion, commitment or join crossing. Recompute/remap
any specialization separately; this experiment disables specialization.
Charge inspected bytes; resource timing intentionally not claimed
identical. Compare uncompressed/compacted graphs both with and without
R03 failure reuse, including typed records and exact raw streams,
terminal prefixes, shared joins, nonzero offsets and resource recovery.
Measure synthetic common prefixes and the existing Zeek/Bro family.
All changes research-only; CI pending.
