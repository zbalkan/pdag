# PDAG normalization grammar fixture

**Purpose:** qualify grammar compilation, graph construction, traversal, ambiguity resolution and extraction before performance optimisation. This is a permanent correctness fixture, not a production grammar.

## Contents

- `normalization-grammar.json`: authoritative data-only fixture. Contains reusable Grok definitions, explicit rule entrypoints, subjects, exact expected records, expected rule IDs, independently checked eligible rule IDs, and structural assertions.
- Tests generate temporary definition files from the JSON when exercising the loader. No separate pattern-file copies are maintained. The JSON entrypoint names remain authoritative; literal-only rules and reusable capture-bearing definitions are distinct.

## Source and adaptation

Rainer Gerhards, *Efficient Normalization of IT Log Messages under Realtime Conditions*, master's thesis, FernUniversität in Hagen, 27 April 2016. Page numbers below refer to printed pages, not PDF page indices. The login examples in §5.2.2 (pp. 26–27, Fig. 4) and simplified firewall examples in §6.2 (pp. 33–36, Figs. 7–9) anchor the corpus. §4.4 (pp. 19–20) motivates specificity and conflicting motifs; Algorithms 6 and 7 (pp. 40–41) motivate construction and traversal. The thesis does not supply these Grok definitions or JSON field schemas. Those, negative inputs and the additional cases are authored adaptations.

The fixture's WORD denotes a non-space token as in the thesis, not the bundled Grok `\b\w+\b` definition. HOSTSPEC is a simplified composite, with an optional slash and decimal port; no full DNS hostname or port-range validation is claimed. IPv4 octets are constrained to 0–255 without multi-digit leading zeroes. The grammar uses PCRE2 with Unicode support, not liblognorm's original byte model. No claim is made about arbitrary structured formats or general CSV syntax.

The thesis's Algorithm 7 assumes positive consumption and checks terminal acceptance when the subject is exhausted before evaluating edges. The project fixture instead permits nullable motifs and uses candidate-first, child-first traversal. This is deliberate, not a claim of literal thesis equivalence. The thesis's common-subpath and disconnected-component design motivates T02/T03; representation as a reusable regex motif is allowed for T02, and reconvergence is separately assessed in T03. The fixture does not mandate general suffix minimisation.

## Execution contract

Each group is independent. Combine `common_definitions` and that group's `definitions`; compile only its `rules` as top-level normalization entrypoints. Unnamed references expand without introducing a capture of their own, while preserving inner named captures. Do not trim a subject or introduce whitespace skipping. Use full-subject matching with original subject offsets.

Expected JSON is exact, with scalar types significant (e.g. 123 and 123.0 differ), absent optional fields distinct from empty strings, and `{}` distinct from `null` (no match). Reject conflicting scalar values/types or scalar/object shapes; accept identical assignments idempotently. `eligible_rules` lists rules with at least one extraction-valid complete match; it is not the expected traversal ordering. `expected_rule` and `expected_record` are the golden result. Rule IDs are qualification metadata, not necessarily public record fields; use test-only instrumentation if the public API does not expose them.

Use the accepted project priority rules (higher rank first, verified strict inclusion before broader motifs, deterministic policy for unknown/incomparable languages). T01/T04 require IPv4 before WORD. If the bounded inclusion checker cannot prove that relation, qualify it explicitly or apply a fixture-local preference permitted by the existing policy; do not report an unproved relation as proven. T05 provides an explicit FLOAT-before-HEX preference. No general priority algorithm changes are implied. G03 deliberately distinguishes candidate-first selection from sequential whole-rule selection, and G04 distinguishes child-first from terminal-first acceptance.

## Qualification sequence

1. Validate isolated grammar compilation and reject each invalid grammar at construction. Do not partially publish a failed build.
2. Compare each isolated rule against an independent complete-rule PCRE2 oracle, including extraction rejection and native backtracking. Compare the set of eligible rules against the fixture.
3. Run each combined rulebase and check the exact golden winner and record. Reverse and deterministically shuffle rule and definition insertion order; the results must not change under the same policy.
4. Check the `graph_checks` for each group. Confirm acyclicity, valid targets, immutable adjacency, correct semantic edge identity and absence of implicit empty literal transitions. For safe common prefixes, verify actual shared motif transitions, not merely shared compiled regex objects. If literal compaction is implemented, compare before/after outcomes and preserve terminal and branch boundaries. If an implementation does not yet expose the required topology or traces, report the corresponding check as not qualified, not passed.
5. Check repeat runs and concurrent independent normalizations against a single finalized graph; no failed extraction may leak. Distinguish runtime errors/resource exhaustion from ordinary no-match. These are execution checks, not timed benchmarks.

## Scope and evidence

The fixture includes 13 valid grammar groups, 81 subjects and 3 invalid grammars. The five ambiguous subjects explicitly exercise narrow/broad priority, overlapping languages, candidate-first order and child-first terminal selection. An independent local native PCRE2 check (whole-rule expansion, terminal callout, extraction validation) confirmed every expected record for its nominated rule, every eligibility set, and rejection of the three invalid grammars. This check is not a production PDAG test; the golden ambiguity winners are derived from the declared traversal policy and must be tested separately. The original standalone native check did not use the pinned Python binding. The fixture is now included in the repository and the isolated compiler/reference tests passed on all three CI platforms at [94e9044](https://github.com/zbalkan/pdag/actions/runs/47411890390). Combined graph invariants and exact ambiguity winners remain unqualified; no latency or throughput claim is made.
