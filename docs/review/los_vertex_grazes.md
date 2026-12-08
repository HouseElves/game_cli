# Slice 2 — independent LOS oracle correction

The original dense numerical oracle classified the two cases below as clear, but the segment walker classified both as blocked. The original 24 fixture cases and three visibility fans passed before and after the correction; neither disputed pair is an explicit fixture expectation.

| Endpoints | Negative nudge chain | Positive nudge chain |
|---|---|---|
| A1–E4 | A1 B1 C2 C3 **D2** D3 E4 | A1 B1 **B2** C2 C3 D3 E4 |
| C1–D5 | C1 C2 **D2** C3 D3 D4 D5 | C1 C2 C3 D3 **C4** D4 D5 |

All endpoints are elevation 1. D2 and B2 are brush; C4 is woods. Each bold hex has an interior intersection of positive length after the ±1e-6 perpendicular nudge. Both traces therefore block under the same-level rule in SPEC §9. The earlier 1024-step sampler misses those very short intervals, even though each resulting sampled chain can still consist of neighbors. Sampling 100,000 steps also missed the A1–E4 slivers in the diagnostic run.

## Correcting the reference, not the rule

For fractional axial coordinates q,r, every side of the flat-top tiling lies on an integer-valued line of one of the three families `q+2r`, `2q+r`, `q-r`. On each nudged segment, enumerate parameter values where any of these three forms is an integer. Between adjacent cuts, a midpoint is in the same cell as every other interior point of that interval (extra cuts inside a cell are harmless). Include these midpoints alongside the original uniform samples and classify each using the oracle's original independent cube-rounding algorithm. This is global point sampling, not the production neighbor/intersection walker. No production imports exist in the oracle.

The repaired oracle and production agree on the entire ordered chain for each nudge, in both directions, on all 630 distinct pairs; visible results also agree in both directions. All fixture expectations remain intact. Two explicit regressions protect the newly identified slivers. The primary algorithm retains SPEC epsilon and all blocking predicates. No original supplied file was changed.

The comparison establishes finite Ridge Farm conformance, not a proof for arbitrary coordinate magnitudes or floating-point tolerances. A separate reviewer should examine the oracle correction and assumptions before accepting the gate.
