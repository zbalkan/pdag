# Experimental research after C09

Baseline: [dda1e80](https://github.com/zbalkan/pdag/commit/dda1e80395a5a4a7c4742ba6ea52bf86eb36a52f), C00–C09 qualified. The negative performance result is not a failed research outcome.

Question: under which conditions does a Grok-compatible PDAG provide an advantage over whole-expression PCRE2? Preserve the baseline; do not optimize merely to make it win.

| Experiment | Status / method |
|---|---|
| E01 Native/literal work | Count actual production native visits and callout dispatches; derive literal attempts/candidates from shared budget, identify hot fragments. |
| E02 Binding offset cost | Constant local match at growing prefix offsets, str vs UTF-enabled bytes, plain/callout/span, ASCII and mixed Unicode. Byte path may revalidate UTF-8; not isolated native offset cost. |
| E03 Delimiter fusion | One unbranched grammar, same typed outcome, split vs fused vs complete native expression. |
| E04 Literal compaction | Test-only compressed trie, uncached both sides, preserve accepting/branch boundaries; physical budget semantics deliberately differ; do not infer equivalent exhaustion. |
| E05 Granularity | Controlled 8-field grammar, delimiter included in every region, vary 1/2/4/8 fields per native execution and field widths. |
| E06 Native compilation | Research-only ordered trie-to-expression prototype; test canonical goldens and corpus, NOOPT vs default native flags. Differences, compile limits and resource-policy changes are experimental results, not hidden. |
| E07 Failure reuse | Cached/uncached graph vs whole NOOPT and factored native default across partition stress. Report resource outcomes separately. |
| E08 Scale | 1/8/32/128/512 disjoint rules with fixed-length prefixes and 0/12/24 characters before the format discriminator. Direct literal trie isolates runtime search from registry-wide rank cost; compare uncompacted, compacted, sequential and experimental native compilation. Native timings are separately sampled. |
| E09 Optional-field amplification | Isolate duplicate capture occurrences in mutually exclusive head alternatives; compare equivalent factored head capture, with overlapping absent/value alternatives unchanged. Inspect ZEEK_FILES cache eligibility and six actual corpus-case work censuses. |
| E10 Region compilation limits | Compile-only inventory of largest native subtrees that fit after a combined expression fails to compile. No assertion of executable partition equivalence. |

Run `PYTHONPATH=src python tests/research_execution.py` (set PYTHONPATH separately on Windows). CI runs on all supported systems. Timing samples are batch means from shared runners; no threshold or production change. E06 compiles the ordered prefix tree, not arbitrary DAG reconvergence. It validates extraction at terminal acceptance, so early conversion resource errors and native resource envelopes can differ. The prototype is single-threaded, intentionally not a new public API. The canonical goldens and qualified graph form the correctness comparison. Native differences are recorded even when they invalidate the hypothesis. No dependency or production-resource changes.


## Phase II experimental results — 2026-12-06

Qualified research revisions: [60bc577](https://github.com/zbalkan/pdag/commit/60bc57719f260d2423856e4e70da51e493e39b1a) ([run 47643360100](https://github.com/zbalkan/pdag/actions/runs/47643360100)), [5e8fe51](https://github.com/zbalkan/pdag/commit/5e8fe5181d7b8ae37223b6f13dfe97dbb391bd22) ([run 47643542310](https://github.com/zbalkan/pdag/actions/runs/47643542310)), and [88cc206](https://github.com/zbalkan/pdag/commit/88cc206b9f196d89c11cb2b6d83379b066c652cd) ([run 47643890017](https://github.com/zbalkan/pdag/actions/runs/47643890017)). All three runs passed on Ubuntu, Windows and macOS. Final research revision: 162 regression tests per OS (486 executions), clean installation, existing performance qualification and all ten research experiments. Binding 0.7.1, native PCRE2 10.47. Timings are diagnostic on shared runners; native pattern compile failures and differences are legitimate research outcomes, not regressions.

### E01: actual work

| Dataset | Subjects | Native invocations | Native callbacks | Literal attempts | Literal candidates |
|---|---:|---:|---:|---:|---:|
| Zeek/Bro | 50 | 3060 | 6186 | 6054 | 2813 |
| Apache/BIND/syslog | 14 | 98 | 282 | 216 | 65 |

The top three hash-field callback counts are SHA-256 1025, SHA-1 513 and MD5 257: 1795/6186 (29.0%). This is a work census, not elapsed-time attribution. E09 identifies the case and cache mechanism below.

### E02: binding overhead

Initial Ubuntu run, constant one-character match after a growing ASCII prefix; median microseconds per match including span retrieval:

| Prefix characters | str | UTF-enabled bytes |
|---:|---:|---:|
| 0 | 2.37 | 2.51 |
| 256 | 2.67 | 2.57 |
| 4096 | 5.59 | 2.65 |
| 32768 | 26.74 | 2.67 |
| 131072 | 98.77 | 2.65 |

Largest mixed Unicode subject (786433 bytes): 584.70 us for str vs 2.58 us for UTF-enabled bytes. The second run confirms substantial offset-dependent growth on both Windows and macOS. Source of binding v0.7.1 translates character/byte positions by scanning prefixes: [Cython implementation](https://github.com/grtetrault/pcre2.py/blob/v0.7.1/src/pcre2/_cy.pyx#L157-L185), [callout span](https://github.com/grtetrault/pcre2.py/blob/v0.7.1/src/pcre2/_cy.pyx#L409-L436), [matching](https://github.com/grtetrault/pcre2.py/blob/v0.7.1/src/pcre2/_cy.pyx#L620-L631). This confirms a real binding cost but not its fraction of corpus latency. Do not equate constant byte-path cost for this last-character probe with absence of UTF-8 validation on all subjects or full Unicode execution equivalence. CPython may cache the UTF-8 buffer; repeated prefix scanning, not repeated encoding of the entire subject, is the demonstrated issue.

### E03/E04/E05: execution granularity

Final E03, 800-character field and invalid suffix, with no memoization in either graph and the same three suffix literal transitions:

| Control | Calls | Candidate events | Median us (Ubuntu) |
|---|---:|---:|---:|
| Detached motif | 802 | 801 | 8634.95 |
| Motif and delimiter | 2 | 1 | 59.13 |
| Complete expression | 1 | 0 | 17.16 |

Equivalent ordinary rejection in all three modes. Native work is not zero merely because there are no terminal callbacks. Immediate delimiter fusion removes unnecessary externally visible candidates. Even with delimiters in each region, E05 finds distinct boundary overhead: eight fields of 32 characters, successful Windows run, 1/2/4/8 fields per native region 61.40/34.66/22.76/16.02 us; whole 9.88 us (run 47643542310). Late rejection 58.68/35.22/21.43/16.39/5.83 us respectively.

E04 (uncached both sides): 300 -> 300 Zeek/Bro nodes and unchanged 11331 calls; 41 -> 32 mixed-corpus nodes and 962 -> 885 calls; 60 -> 18 synthetic literal nodes and 378 -> 63 calls. Second-run synthetic timing benefit 3.69–4.40x across platforms; mixed 1.05–1.08x; no demonstrated family benefit. Compression uses physical budgets; resource-envelope equivalence has not been shown. Do not implement as a solution to Zeek/Bro performance.

### E06/E10: native compilation

All 81 canonical golden subjects, including all 13 groups, exact winning rule, typed extraction and rejection, matched the experimental factored expression in both NOOPT and default modes on all three platforms. Example: Ubuntu T03 batch median 1483.06 us graph versus 86.08 us native NOOPT in run 47643542310. These are batch means, not individual latency percentiles. The full expression compiler failed for both representative rule groups with native "regular expression is too large" in both modes. Compilation-frontier experiment at final revision:

| Dataset | Root source chars / captures / markers | Failed region attempts | Compilable regions (node, depth, source chars, accepting markers) |
|---|---|---:|---|
| Zeek/Bro | 18280 / 161 / 8 | 5 | (74,5,1984,1), (215,5,4635,1), (3,3,6425,6) |
| Apache/BIND/syslog | 12803 / 48 / 5 | 1 | (1,1,3232,1), (10,1,125,1), (19,1,1192,1), (36,1,94,1), (38,1,92,1) |

All identities represented; no accepting nodes left outside the compilable subtrees. Compilation alone does not qualify execution from an arbitrary offset, local precedence across regions, extraction conflicts or resource behavior. Compiled representation size is not simply source length: the 512-rule synthetic pattern (up to 29838 source chars) compiles. The prototype performs a terminal scan of all fields and accepting markers, an O(rule/capture inventory) cost for successful paths, not an inherent cost of native compilation. Its single-threaded callback state is deliberately not a public runtime.

Counterexample: 641-digit integer followed by an invalid suffix. Existing graph raises integer conversion resource error; native terminal extraction normally rejects without invoking conversion in both flag modes. This invalidates unqualified claims of behavioral equivalence even when all ordinary canonical results agree. Do not substitute the prototype for production.

### E07: failure reuse compared with native execution

| Fields | Uncached graph | Cached graph (calls) | Whole NOOPT | Factored native default |
|---:|---|---|---|---|
| 4 | reject | reject (27) | reject | reject |
| 8 | reject | reject (75) | reject | reject |
| 16 | reject | reject (171) | reject | reject |
| 40 | application call exhaustion | reject (459) | reject | reject |
| 80 | application call exhaustion | reject (939) | native match exhaustion | reject |

All three platforms agree. Resource envelopes differ; this does not establish a performance ratio or universal superiority. The cache prevents repeated state expansion in the interpreted graph. Default native optimization independently avoids exhaustion in this test, so cache benefit alone cannot establish architectural value.

### E08: rulebase scale and format discrimination

Synthetic literal-disjoint grammar with 1/8/32/128/512 rules and 0/12/24 characters before the decimal format discriminator. Same length per format, same typed integer extraction. Tries are directly constructed, not the complete production registry; ranking is immaterial for disjoint literal siblings. The decimal IDs have additional common digits, so 0 is not zero total prefix sharing. The samples are first/middle/last successes (deduplicated at one rule) and two rejects, not a measured distribution of production messages. Native times are separately sampled. Ubuntu second run, 24 common characters:

| Rules | Uncompacted nodes | Compacted nodes | Whole success us | Compacted success us | Whole rejection us | Compacted rejection us | Native success us | Native rejection us |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 31 | 3 | 13.37 | 31.29 | 3.59 | 12.59 | 9.42 | 1.95 |
| 8 | 52 | 18 | 22.84 | 53.64 | 21.88 | 29.91 | 16.87 | 2.00 |
| 32 | 127 | 70 | 56.66 | 57.21 | 86.28 | 43.24 | 45.41 | 4.48 |
| 128 | 425 | 273 | 187.20 | 77.03 | 333.33 | 59.97 | 151.57 | 2.84 |
| 512 | 1620 | 1084 | 715.03 | 78.37 | 1360.38 | 68.04 | 627.96 | 5.26 |

At 512 rules the compacted trie is about 9–12x faster than the sequential control on success across the three platforms. This establishes a crossover for this simple synthetic workload, not a general threshold. The next baseline must include fixed-discriminator dictionary dispatch and equivalent optimized whole expressions; the synthetic grammar is amenable to direct dispatch, so beating sequential evaluation does not establish that the graph is necessary. A real larger heterogeneous motif-sharing corpus is also needed.

### E09: optional-field amplification and extraction representation

The ZEEK_FILES single-rule path has 47 nodes; only 5 qualify for failed-state reuse. The TX_HOSTS motif contains two potential server.ip captures in mutually exclusive alternatives and RX_HOSTS two client.ip captures. Current static analysis conservatively treats the potential ancestor captures as inconsistent, excluding downstream nodes. In the full family, case 49 (multiple-hosts) alone invokes 1469 native visits, 2496 callbacks (40.35% of 6186) and 2494 literal attempts, including all 1025 SHA-256 callbacks. The other five additional family cases 44–48 have 86/33/23/23/23 callbacks. Optional field alternatives match a dash as absent or present (two assignments at the same endpoint). This is a credible corpus explanation corroborated by the controlled experiment, not yet a safe general cache redesign.

Controlled head capture placement: (?:%{ALPHA:x}|%{DIGIT:x}) vs %{HEAD:x}, where ALPHA=[a-z], DIGIT=[0-9], HEAD=(?:[a-z]|[0-9]). The two branches are disjoint, same single-character consumption and same extraction. The trailing optional fields remain unchanged, each allowing absent or captured dash. Both head spellings reproduce the valid record. Ordinary rejection or exhaustion on the invalid suffix:

| Optional fields | Nodes / eligible original | Nodes / eligible factored | Original graph calls | Factored cached calls | Factored uncached calls |
|---:|---|---|---:|---:|---:|
| 4 | 14/1 | 14/14 | 63 | 11 | 63 |
| 8 | 22/1 | 22/22 | 1023 | 19 | 1023 |
| 12 | 30/1 | 30/30 | 16383 | 27 | 16383 |
| 16 | 38/1 | 38/38 | 100000 (exhausted) | 35 | 100000 (exhausted) |

Identical evidence on all three platforms. Cached events 14/26/38/50; cache hits 4/8/12/16. Whole NOOPT rejects all normally. For this grammar the unexhausted original call counts follow 2^(m+2)-1; the cached factored counts 2m+3. This isolates capture representation interacting with cache eligibility rather than a cheaper regex. Never enable the cache for all nodes: ancestor extraction conflicts can affect acceptance. Investigate actual consistent prefix assignments and disjoint downstream paths, or sound mutual-exclusion metadata. Early conflict rejection may change resource-error ordering and requires explicit qualification. No rewrite of the real Zeek definitions or cache rule was made.

## Research disposition

The PDAG hypothesis is conditionally supported, not universally validated: sharing can beat sequential matching for a large set of disjoint formats, while highly fragmented native continuations lose on small regex-heavy rule groups. Monolithic native compilation is promising for small canonical grammars but fails representative corpus compile limits and changes resource semantics. The most actionable next investigations are (1) sound failure-state reuse with extraction consistency and a real case-49 regression; (2) qualified coarse/native regions with delimiter-context preservation and complete-expression/dispatch controls; (3) direct discriminator lookup and larger realistic rulebases, including default-optimized/JIT whole-expression controls only on outcome-equivalent scopes; (4) byte-oriented execution with Unicode, offsets, extraction and resource qualification. Do not introduce multiple production strategies, broad regex analysis, new bindings or raised limits absent evidence. Keep C00–C09 and the existing public runtime unchanged. No production code, dependencies, limits or precedence policy changed during Phase II.

## Proposed next architecture

[ADR-0002 — Native-region normalization research target](adr/0002-native-region-normalization.md) records the evidence-based design hypothesis and explicit acceptance gates. It is proposed, not a change to the qualified production runtime or accepted ADR-0001.

## Procedural IR direction

See [PIR research programme](PROCEDURAL-RESEARCH.md). The procedural PDAG is an independent research target; existing production and regex-native experiments remain controls.
