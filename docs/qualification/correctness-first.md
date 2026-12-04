# A10 — Correctness-first engineering

Correctness takes precedence over performance. Select data structures and algorithms for their semantic contracts, invariants, deterministic behaviour, appropriate complexity, simplicity and maintainability. Establish termination and resource bounds independently of performance measurements. Compilation transformations must preserve the declared normalization semantics.

Retain motif sharing, registry-derived priority ordering and immutable adjacency as architectural requirements. Defer speculative micro-optimizations until representative qualification establishes their value. M21 selective capture extraction is appropriate because it retrieves only required fields. M22 atomic fast path and proposed M23A boundary pruning remain deferred. M23 profiling is evidence, not an implementation mandate. Proceed with M24 family qualification and M25 registry-derived priorities. A01–A09 remain unchanged.
