# Output A1 — VMI Layout Lowering Coverage Matrix

**Date:** 2026-08-08 (definition layer added 2026-08-09)  
**Primary codebase:** `/home/happybot/projects/PTOAS-vmi/`  
**Algebra frame:** [`../rfc_vmi_layout_algebra.md`](../rfc_vmi_layout_algebra.md)  
**Layer 1 definitions:** [`layout_types.md`](layout_types.md), [`morph_algebra.md`](morph_algebra.md), [`isa_op_catalog.md`](isa_op_catalog.md)  
**Spill RFC catalog:** [`../rfc_vmi_spill_layout_reference.md`](../rfc_vmi_spill_layout_reference.md)  
**Benchmark evidence:** [`benchmark_catalog.md`](benchmark_catalog.md)

## Repo status

| Repo | VMI layout stack | Note |
|------|------------------|------|
| **PTOAS-vmi** | Yes (newest) | Audit target |
| **PTOAS-main** | Yes (~270 lines behind) | Merge from vmi before relying |
| **PTOAS-vpto** | **Missing** | No `vmi-layout-*` passes |

Today's pipeline (no StageSplit):

```text
VMI IR → vmi-layout-assignment → vmi-layout-propagation (ensure_layout)
      → vmi-to-vpto → VPTO → LLVM
```

---

## Morph catalog coverage

| Morph | Status | Evidence | Note |
|-------|--------|----------|------|
| KeepLive / identity contiguous | **partial** | `VMILayoutAssignment.cpp` default contiguous; `VMILayoutPropagation` identity `ensure_layout` | No KeepLive vs MaterializeBoundary policy |
| Compact(G) store → Expand(G, E2B\|BRC) load | **partial** / **user-manual** | Assignment seeds + `VMIToVPTO` E2B/BRC/`group_store`; quant still writes `recip_ub` + `dist_mode="brc"` | Lowering works when user emits ops; **no auto stage-boundary insert** |
| DINTLV / INTLV on load/store | **implemented** (subset) | `VMIToVPTO` `vldsx2 DINTLV_*`, store INTLV; needs `deinterleaved` layout seed or explicit op | Not inferred from loop metadata alone |
| Pack / Unpack (PK/UNPK) | **partial** | lane_stride 2/4 catalog; PK4 on group_store | No general pack-on-quant-store inference |
| Group reduce → `vcg*` | **implemented** | Assignment seeds + `Vcgadd/Vcgmax/Vcgmin` lowering | Multi-block fold trees supported |
| Grouped bcast: UB BRC | **partial** | Direct `BRC_B*` on `VldsOp` when `group_broadcast_load` present | Not auto-chosen over EXU |
| Grouped bcast: `vselr` | **implemented** | `lowerGroupBroadcastParts` default in-reg path | Default realization today |
| Grouped bcast: `vbrc` | **partial** | Ungrouped → `vdup`; grouped goes vselr path | Quant uses user `vbrc` for constants/masks |
| Grouped bcast: masked recompute | **missing** | Doc only (`vmi-isa/04-broadcast.md`) | No lowering |
| StageSplit (auto stage cut) | **missing** | Spill RFC only; no pass in PTOAS-vmi | Quant = manual 2× SimdVF |
| MaterializeBoundary (compiler edge) | **missing** | Spill RFC IR sketch only | Core RFC ask |
| Stride / gather / NZ (v2+) | **partial** | `Vsldb`/`Vsstb`, `vgather2`; assignment stays contiguous | NZ/fractal deferred |

**Status legend:** `implemented` = compiler owns when IR present; `partial` = subset or needs user hints; `user-manual` = correct only if programmer writes morph; `missing` = not in compiler.

---

## Spill RFC pattern groups (~6) vs compiler

| # | RFC group | ~Families | Compiler today |
|---|-----------|----------:|----------------|
| 1 | Load DINTLV / BRC / UNPK | ~16 | **partial** — dist when layout/op present |
| 2 | In-reg dintlv/intlv between stages | ~8 | **partial** — `ensure_layout` EXU; no auto stage cut |
| 3 | PART_EVEN/ODD split-cast | ~11 | **partial** — cast seeds + channel split/merge |
| 4 | Broadcast + reduce | ~9 | **partial** — `vcg*` + vselr; E2B/BRC if user writes GBL |
| 5 | Basic gather/scatter | ~6 | **partial** — lowers; no layout-hint planner |
| 6 | Stride / NZ `block_stride` | ~5 | **partial** — lite vsstb; NZ out of scope |

---

## Kernel ownership (who writes the morph)

| Kernel | Pattern | Owner |
|--------|---------|-------|
| `per_token_cast_vmi` | 2 VF, `recip_ub` + `dist_mode="brc"` | **user-manual** |
| `per_block_cast_vmi` | Intra-VF phase cut + brc reload | **user-manual** |
| `cast_back_vmi` | compact load + `vbrc` (ASC: E2B) | **user-manual** |
| CI `example_simdvf_per_token_cast_to_fp8` | Single VF, in-reg `vdup` | no spill needed |

---

## Benchmark-backed lowering coverage

The morph-level table above answers “does code exist?” The table below answers
“which real benchmark proves the rule is exercised?”

| Algebra rule | Lowering status | Locked benchmark IDs | Evidence gap |
|--------------|-----------------|----------------------|--------------|
| R0 KeepLive | partial policy; identity lowering works | Q-CI-PT-01/02, TK-MHC-01/02, TK-MOE-01, TK-SWI-01, P-ID-01/02/03 | expand PT-01 across group_block shapes |
| R1 ScalarBcast | BRC and `vdup` lower | Q-CI-PT-01, TK-MHC-01/02, P-BRC-01, P-RED-02 | MHC post/pre_apply_mix already emit `dist_mode='brc'`; prove vs `vdup` |
| R2 GroupReduce | `vcg*` implemented | Q-VMI-01/02, P-RED-01/01B/02, P-QUANT-01/03 | P-RED-01 +352% is a masked workaround; compare against direct-group P-RED-01B on matching shape |
| R3 GroupExpand | vselr implemented; BRC/E2B explicit only | Q-VMI-01/02/03/04, P-BRC-02/03/04 | **critical:** generated BRC/E2B/vselr/vbrc variants missing |
| R4 DintlvIntlv | implemented for catalog widths | P-RED-01B, P-QUANT-01/02, P-INT-01..04 | compare LSU vs EXU candidates on identical contracts |
| R5 PackUnpack | partial lane_stride catalog | Q-CI-PT-01, Q-CI-CAST-*, Q-VMI-01/03/04, P-PACK-01..04 | assert PK/UNPK selection after layout assignment |
| R6 PartConvert | partial | Q-VMI-03, P-RED-01, P-PACK-01..03 | assert parity map / no redundant interleave |
| R7 Gather | explicit gather lowers | P-GATH-01..03 | no layout-aware planner (v2+) |
| R8 StrideNZ | explicit lite paths lower | P-NZ-01..03, P-PACK-04 | +57–59% FA gaps; no joint planner |
| R9 StageBoundary | **missing** | Q-VMI-01..04, P-BRC-04 | compiler does not construct candidate edge |

For exact files, measured cycles, logical patterns, and candidate sets, use
the benchmark catalog. No rule is marked “min-cost proven” until every legal
candidate for its locked benchmark has a lowering and CA rank.

---

## Priority gaps (Output A action list)

1. **No StageSplit / MaterializeBoundary** — blocks compiler-owned compact→E2B at reduce→apply.
2. **No auto broadcast realization choice** — always vselr in-reg when `group_broadcast`; UB BRC and masked-recompute not cost-selected.
3. **No KeepLive vs spill heuristic** — layout assigns views; never decides cross-VF materialization.
4. **PK/UNPK / DINTLV not inferred from consumer shape / loops** — need explicit seeds.
5. **Stride/NZ/gather planners thin** — v2+.
6. Track **PTOAS-vmi** (not vpto) for TileLang VMI backend audits.

---

## Coverage summary

| Bucket | Count (morphs above) |
|--------|---------------------:|
| implemented | 2 (`vcg*`, `vselr` bcast) |
| partial | 7 |
| user-manual (auto path) | Compact↔Expand stage edge |
| missing | StageSplit, MaterializeBoundary, masked-recompute bcast |

**Bottom line:** Explicit-op lowering in PTOAS-vmi covers a large share of the
RFC catalog when users emit the right ops. R3/R9 identical-contract candidates
are now **offline cost-ranked** (L2 68/68 + L1 70/70); compiler-owned
StageSplit / MaterializeBoundary is still **missing**, and **hard** min-cost
claims still need device msprof ranks (blocked on non-NPU host).
