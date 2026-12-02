# ADR-0001: Deterministic Grok-compatible normalization

Status: Accepted (architectural decisions Q01–Q05); implementation qualification ongoing.

## Context

The main and regex-package branches contain overlapping prototypes. The main branch uses PCRE2 and an existing classifier. The experimental branch introduces edge priorities and a custom graph, but its traversal and extraction semantics are not yet correct. The goal is log normalization, not merely matching.

## Decisions

* Q01: Consolidate selectively from main, preserving PCRE2 and the existing classifier. Retain the original sample corpus. Do not merge the experimental branch wholesale.
* Q02: Establish provable language inclusion and equivalence when supported. Treat unanalysed relationships as UNKNOWN. Select deterministic precedence with a topological ordering; do not identify JIT size, capture count, or pattern names with specificity.
* Q03: Permit optional integer administrative preferences among currently available ordering classes. Preferences cannot invert a verified strict inclusion. Equivalent motifs share a rank; conflicting preferences within an equivalent class are rejected.
* Q04: Preserve regex consumption semantics. Combine dependent fragments where necessary. Investigate public PCRE2 callouts as a mechanism for continuation-aware matching and rejecting unsuitable captures. Do not split arbitrary regexes into independent single-result matchers.
* Q05: Reject a candidate path on conflicting assignments or scalar/object conflicts. Repeated assignments of an identical value and type are idempotent. Explicit aggregation is outside the initial contract.

## Runtime contract

Use edge-based priorities, immutable finalized adjacency, stable transition order keys, explicit accepting states, full subject consumption, and transactional extraction. Return the first complete success in local precedence order, not a purported globally most-specific rule. Do not sort per message or prune by node identity. Higher integer ranks take precedence.

An invalid graph or rulebase fails validation. An unsuccessful candidate is distinct from a runtime regex error. Exact resource and public error contracts remain to be qualified.

## Consequences and limitations

The original proof fragment reversed seven of ten reference relationships in the actual 171-pattern registry. A bounded Thompson NFA and product-state comparison now handles a restricted regular fragment: ASCII literals and classes, Unicode word/digit/whitespace predicates under pinned default PCRE2 str options, groups, concatenation, alternation and bounded/unbounded repetition. A pair of outer word boundaries is removed only for a nonnullable word-only language. Construction and product exploration are bounded; unsupported syntax, resource-budget exhaustion, and arbitrary assertions remain UNKNOWN. Exact source equivalence and greedy/lazy dot-star equivalence are recognized separately.

A direct Grok union may establish non-strict inclusion of its constituents when the expanded source is verified and branches are isolated from capture references, global directives, control verbs and unsupported constructs. This is a separate structural policy constraint; it is not automatically classified as strict inclusion. Proven equivalence and strict constraints are preserved. Unknown motifs are ordered by policy, not purported semantic specificity.

The reference dataset now has eight automatic strict-subset proofs and two isolated-union inclusion proofs with concrete PCRE2 strictness witnesses. All ten precedence relationships are correct. This is not a qualified general specificity estimator for arbitrary PCRE2. No claims are made about unsupported flags or contextual prefix-language inclusion.

The existing classifier was changed only after actual full-library compilation exposed native named extraction captures classified as base patterns. Native named-field translation in complex rules remains outstanding.

The new graph and terminal regex matcher are qualified components, not yet the active GrokLogNorm pipeline. The terminal matcher uses original subject offsets and currently returns one capture assignment per match. A separate experiment establishes public PCRE2 callout backtracking; callback integration and resource qualification are pending. Conversion currently uses strict ASCII decimal integers and finite decimal floats; this provisional policy is not a claim of exact Logstash conversion equivalence.

## References

* Rainer Gerhards, Efficient Normalization of IT Log Messages under Realtime Conditions, 2016, section 6.3, algorithms 6 and 7: https://www.fernuni-hagen.de/mi/fakultaet/emeriti/docs/schiffmann/rainer_gerhards.pdf
* Donald Miner, Pairing Strings to Their Most Specific Regular Expression Match Out of a Set of Regexps, 2006: https://www.csee.umbc.edu/wp-content/uploads/sites/659/2022/06/Miner-Pairing-Strings-RegExps.pdf
* PCRE2 Python binding: https://github.com/grtetrault/pcre2.py
