# ADR-0001: Deterministic Grok-compatible normalization

Status: Accepted (architectural decisions Q01–Q05); implementation qualification ongoing.

## Context

The main and regex-package branches contain overlapping prototypes. The main branch uses PCRE2 and an existing classifier. The experimental branch introduces edge priorities and a custom graph, but its traversal and extraction semantics are not yet correct. The development branch contains independently tested replacement components; the public GrokLogNorm API still instantiates the legacy NetworkX PDAG. The goal is log normalization, not merely matching.

## Decisions

* Q01: Consolidate selectively from main, preserving PCRE2 and the existing classifier. Retain the original sample corpus. Do not merge the experimental branch wholesale.
* Q02: Establish provable language inclusion and equivalence when supported. Treat unanalysed relationships as UNKNOWN. Select deterministic precedence with a topological ordering; do not identify JIT size, capture count, or pattern names with specificity.
* Q03: Permit optional integer administrative preferences among currently available ordering classes. Preferences cannot invert a verified strict inclusion. Equivalent motifs share a rank; conflicting preferences within an equivalent class are rejected.
* Q04: Preserve regex consumption semantics. Combine dependent fragments where necessary. Investigate public PCRE2 callouts as a mechanism for continuation-aware matching and rejecting unsuitable captures. Do not split arbitrary regexes into independent single-result matchers.
* Q05: Reject a candidate path on conflicting assignments or scalar/object conflicts. Repeated assignments of an identical value and type are idempotent. Explicit aggregation is outside the initial contract.

## Runtime contract

Use edge-based priorities, immutable finalized adjacency, stable transition order keys, explicit accepting states, full subject consumption, and transactional extraction. Return the first complete success in local precedence order, not a purported globally most-specific rule. Do not sort per message or prune by node identity. Higher integer ranks take precedence. At a fully consumed accepting node, attempt materialization before exploring zero-width continuations, as in the replacement graph. A rejected materialization permits further search. This terminal-first policy is explicit and is not identical to the liblognorm walker's child-first check.

An invalid graph or rulebase fails validation. An unsuccessful candidate is distinct from a runtime regex error. Exact resource and public error contracts remain to be qualified.

## Source-validated architecture

The liblognorm v2 walker at [8b92d01d](https://github.com/rsyslog/liblognorm/tree/8b92d01d5bcc7ca742382bc6c8f2d68462956af5) confirms the parse-DAG design: parser transitions carry priorities and target nodes ([pdag.h, lines 83–86](https://github.com/rsyslog/liblognorm/blob/8b92d01d5bcc7ca742382bc6c8f2d68462956af5/src/pdag.h#L83-L86)); adjacency is sorted during optimization ([pdag.c, lines 393–430](https://github.com/rsyslog/liblognorm/blob/8b92d01d5bcc7ca742382bc6c8f2d68462956af5/src/pdag.c#L393-L430)); recursive traversal tries alternatives after downstream failure and commits field values after successful continuation ([pdag.c, lines 1630–1728](https://github.com/rsyslog/liblognorm/blob/8b92d01d5bcc7ca742382bc6c8f2d68462956af5/src/pdag.c#L1630-L1728)). Built-in priorities are manually assigned, with lower values preferred and user priorities taking precedence. PyLogNorm deliberately uses higher ranks first and preserves proven strict inclusion against overrides. The comparison concerns the classical walker, not the optional Turbo VM.

The reference architecture does not establish arbitrary PCRE2 decomposition. Built-in parsers define their consumption explicitly; independently compiled Grok motifs can have multiple valid endpoints, depend on surrounding subject context, or interact through captures and backtracking. A successful local match is insufficient evidence of a valid continuation.

The integration design therefore retains the existing loader/classifier and PCRE2, adds a semantics-preserving Grok rule compiler, constructs shared compatible prefixes in the custom graph, and finalizes immutable ordered adjacency once. Use original subject offsets, not sliced remainders. Retain dependent expressions as composite terminal transitions where safe decomposition cannot be established. Share transitions only when matching, consumption and extraction semantics are identical; equivalent standalone languages are not sufficient. A prefix trie already satisfies the DAG requirement; suffix merging and general graph minimization are not initial requirements.

The compiler must preserve literal text, regex operators, nested references, capture identities and conversion metadata. A complete-rule PCRE2 reference normalizer belongs in qualification, not as a second production engine. It must distinguish matching and extraction correctness from inter-rule precedence. First-capture-only matching is insufficient when conversion or assignment conflicts reject a candidate and another capture assignment could succeed. Public callouts are a qualified feasibility experiment, not a mandate to invoke Python callbacks on every match. Any production use must preserve regex semantics and pass resource and performance qualification.

Base-motif ranks do not automatically define composite-transition precedence. The compiler must establish and test a deterministic local precedence contract before integration; sums, averages and global path scores are not justified defaults. Standalone language inclusion is a semantic reference for priority, not a proof of contextual transition equivalence. Adding unrelated motifs can change the relative rank of incomparable motifs; stability requirements must be explicit.

Keep the bounded inclusion algorithm and isolated-union constraints as the accepted implementation under qualification. Do not extend the proof grammar or add a JIT-weighted hybrid without evidence of practical benefit. Compiled/JIT size, capture count and minimum length may be comparison baselines, not semantic specificity measures. Evaluate incremental normalization correctness, ambiguity resolution, initialization cost and throughput against simpler precedence. Any change to Q02/Q03 requires an explicit decision rather than silent removal.

Retain the immutable assignment tuples as the correctness baseline; an append-only extraction journal and failed-state memoization are deferred until profiling and semantic constraints justify them. No runtime sorting, graph library, strategy framework or general regex backtracking reimplementation is required by the proposed engine. Resource-limit exhaustion must be distinguishable from ordinary no-match.

## Consequences and limitations

The original proof fragment reversed seven of ten reference relationships in the actual 171-pattern registry. A bounded Thompson NFA and product-state comparison now handles a restricted regular fragment: ASCII literals and classes, Unicode word/digit/whitespace predicates under pinned default PCRE2 str options, groups, concatenation, alternation and bounded/unbounded repetition. A pair of outer word boundaries is removed only for a nonnullable word-only language. Construction and product exploration are bounded; unsupported syntax, resource-budget exhaustion, and arbitrary assertions remain UNKNOWN. Exact source equivalence and greedy/lazy dot-star equivalence are recognized separately.

A direct Grok union may establish non-strict inclusion of its constituents when the expanded source is verified and branches are isolated from capture references, global directives, control verbs and unsupported constructs. This is a separate structural policy constraint; it is not automatically classified as strict inclusion. Proven equivalence and strict constraints are preserved. Unknown motifs are ordered by policy, not purported semantic specificity.

The reference dataset now has eight automatic strict-subset proofs and two isolated-union inclusion proofs with concrete PCRE2 strictness witnesses. All ten precedence relationships are correct. This is not a qualified general specificity estimator for arbitrary PCRE2. No claims are made about unsupported flags or contextual prefix-language inclusion.

The existing classifier was changed only after actual full-library compilation exposed native named extraction captures classified as base patterns. Native named-field translation in complex rules remains outstanding.

The new graph and terminal regex matcher are qualified components, not yet the active GrokLogNorm pipeline. The terminal matcher uses original subject offsets and currently returns one capture assignment per match. A separate experiment establishes public PCRE2 callout backtracking; callback integration and resource qualification are pending. Conversion currently uses strict ASCII decimal integers and finite decimal floats; this provisional policy is not a claim of exact Logstash conversion equivalence.

For source findings, evidence status and ordered integration gates, see [qualification checkpoint](../qualification/deterministic-normalization-checkpoint.md). Component qualification does not establish public API readiness or a throughput advantage.

## References

* Rainer Gerhards, Efficient Normalization of IT Log Messages under Realtime Conditions, 2016, section 6.3, algorithms 6 and 7: https://www.fernuni-hagen.de/mi/fakultaet/emeriti/docs/schiffmann/rainer_gerhards.pdf
* Donald Miner, Pairing Strings to Their Most Specific Regular Expression Match Out of a Set of Regexps, 2006: https://www.csee.umbc.edu/wp-content/uploads/sites/659/2022/06/Miner-Pairing-Strings-RegExps.pdf
* PCRE2 Python binding: https://github.com/grtetrault/pcre2.py
