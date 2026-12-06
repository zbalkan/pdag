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
