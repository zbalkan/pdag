# Procedural IR research (PIR)

Status: research only; ADR-0001 remains the accepted production contract. Baseline c2b5d894405919f5787516f995eab785a2933482. The revised question is whether Grok can be a frontend for a compiled procedural PDAG, not whether a regex-backed dispatcher can be optimized. Preserve E01–E22 and both alternative branches as comparative controls.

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
