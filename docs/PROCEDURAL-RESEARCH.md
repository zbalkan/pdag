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
