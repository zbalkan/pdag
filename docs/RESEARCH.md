# Experimental research after C09

Baseline: [dda1e80](https://github.com/zbalkan/pdag/commit/dda1e80395a5a4a7c4742ba6ea52bf86eb36a52f), C00–C09 qualified. The negative performance result is not a failed research outcome.

Question: under which conditions does a Grok-compatible PDAG provide an advantage over whole-expression PCRE2? Preserve the baseline; do not optimize merely to make it win.

| Experiment | Status / method |
|---|---|
| E01 Native/literal work | Count actual production native visits and callout dispatches; derive literal attempts/candidates from shared budget, identify hot fragments. |
| E02 Binding offset cost | Constant local match at growing prefix offsets, str vs UTF-enabled bytes, plain/callout/span, ASCII and mixed Unicode. Byte path may revalidate UTF-8; not isolated native offset cost. |
| E03 Delimiter fusion | One unbranched grammar, same typed outcome, split vs fused vs complete native expression. |
| E04 Literal compaction | Test-only compressed trie, uncached both sides, preserve accepting/branch boundaries; physical budget semantics deliberately differ. |
| E05 Granularity | Future controlled decomposition sweep; E03 is a minimal local probe, not a general sweep. |
| E06 Native compilation | Research-only ordered trie-to-expression prototype; test canonical goldens and corpus, NOOPT vs default native flags. Differences, compile limits and resource-policy changes are experimental results, not hidden. |
| E07 Failure reuse | Cached/uncached graph vs whole NOOPT and factored native default across partition stress. Report resource outcomes separately. |
| E08 Scale | Future controlled rule-count and prefix-commonality sweep. |

Run `PYTHONPATH=src python tests/research_execution.py` (set PYTHONPATH separately on Windows). CI runs on all supported systems. Timing samples are batch means from shared runners; no threshold or production change. E06 compiles the ordered prefix tree, not arbitrary DAG reconvergence. It validates extraction at terminal acceptance, so early conversion resource errors and native resource envelopes can differ. The prototype is single-threaded, intentionally not a new public API. The canonical goldens and qualified graph form the correctness comparison. Native differences are recorded even when they invalidate the hypothesis. No dependency or production-resource changes.
