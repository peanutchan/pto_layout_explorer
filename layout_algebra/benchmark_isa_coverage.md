# Benchmark × layout × ISA coverage verify

Cross-check of locked IDs in [`benchmark_catalog.md`](benchmark_catalog.md)
against Layer-1 definition artifacts:

- [`layout_types.md`](layout_types.md)
- [`morph_algebra.md`](morph_algebra.md)
- [`isa_op_catalog.md`](isa_op_catalog.md) / [`isa_op_catalog.yaml`](isa_op_catalog.yaml)

**Verdict (2026-08-09):** locked set layouts + ISA used are **covered** in the
definition catalog. R7/R8 remain **v2+ evidence** but are catalogued (not
omitted). Compiler gaps (`StageSplit`, `Expand_masked_recompute`, proposed HW)
are marked explicitly — not silent holes.

Status legend:

| Status | Meaning |
|--------|---------|
| **ok** | layout + ISA present; morph defined |
| **ok*** | present; known legalize/stack caveat |
| **v2** | catalogued; proof deferred to v2+ |
| **ctrl** | control / schedule / host — not a device morph win |
| **gap** | missing from catalog (must be zero for locked set) |

---

## 1. Algebra rules R0–R9

| Rule | Layouts | ISA / morphs | Status |
|------|---------|--------------|--------|
| R0 KeepLive | contiguous | identity; eltwise | ok |
| R1 ScalarBcast | expand | `vdup`/`vdupv`, `vlds.BRC` | ok |
| R2 GroupReduce | compact, vlane_32B | `vcmax`/`vcg*`; Compact; ToVLane | ok |
| R3 GroupExpand | compact→expand | BRC_BLK / E2B / `vbrc` / `vselr` | ok* |
| R4 DintlvIntlv | deinterleave, interleave, parity | `vlds.DINTLV`/`vsts.INTLV`, `vdintlv`/`vintlv`, `vldsx2`/`vstsx2` | ok |
| R5 PackUnpack | pack, unpack | `PK*`/`UNPK*`, `PK4`/`UNPK4`, PackHigher/Lower | ok |
| R6 PartConvert | part, parity | `vcvt` PART, UNPK4/PK4 | ok |
| R7 Gather | index + mem | `vgather*`/`vgatherb`/`vselr`/`vscatter` | v2 |
| R8 StrideNZ | nz, mem_nz, mem_block_stride | `vsstb`, block_stride | v2 |
| R9 StageBoundary | any + mem edge | MaterializeBoundary; StageSplit **missing_compiler** | ok* |

---

## 2. Locked TileLang CI / VMI

| ID | Layouts used | ISA / morphs | Status |
|----|--------------|--------------|--------|
| Q-CI-PT-01 | contiguous, pack, expand | `vcmax`, `vdupv`, `PK4_B32` | ok |
| Q-CI-PT-02 | contiguous (fragment) | SimtVF reduce/scale; no forced UB morph | ok |
| Q-CI-CAST-* | pack/unpack, part | UNPK/PK/`PK4`/`UNPK4`, `vcvt` | ok |
| Q-CI-BS-FP8/FP4-* | pack, nz (consumer) | packed store + fractal/NZ consumer | ok (consumer) |
| Q-CI-GEMM-FP8 | pack | fp8 gemm consumer | ok (consumer) |
| Q-CI-VEC-FP8 | contiguous, pack | vecadd width control | ok |
| Q-CI-PERF-BS | nz/pack | perf anchor | ctrl |
| Q-VMI-01 | compact, expand, pack | group amax, ST+BRC, PK | ok |
| Q-VMI-02 | compact, expand | G=4 ST+BRC | ok |
| Q-VMI-03 | compact, expand, pack | E2B/`vbrc`/`vselr`, convert | ok* |
| Q-VMI-04 | (01+03) | stage boundary composition | ok |

---

## 3. Locked PTO DSL (P-*)

| ID | Layouts | ISA | Status |
|----|---------|-----|--------|
| P-BRC-01 | expand | `vload` BRC vs `vdup` | ok |
| P-BRC-02 | compact→expand | `vlds` BRC_BLK hoist | ok |
| P-BRC-03 | host-tiled mem | HostTile | ctrl |
| P-BRC-04 | compact→expand | BRC boundary | ok |
| P-RED-01 | contiguous, mask | `vsel`, `vcmax`×4 (workaround) | ok |
| P-RED-01B | deinterleave, compact | DINTLV, `vcmax(group=8)` | ok |
| P-RED-02 | contiguous→scalar | fold+`vcmax` | ok |
| P-QUANT-01 | deinterleave, compact | DINTLV + group reduce | ok |
| P-QUANT-02 | deinterleave, interleave | DINTLV→INTLV | ok |
| P-QUANT-03 | pack, part | reduce + width morph | ok |
| P-QUANT-04 | contiguous / abstract intlv | width convert | ok |
| P-INT-01 | deinterleave, interleave | LSU DINTLV/INTLV | ok |
| P-INT-02 | parity / channel | DINTLV/INTLV inferred | ok |
| P-INT-03 | deinterleave | B8 DINTLV | ok |
| P-INT-04 | deinterleave | `vldsx2`/`vstsx2` | ok |
| P-PACK-01 | pack | PK store | ok |
| P-PACK-02 | part, pack | PART + PK4 | ok |
| P-PACK-03 | pack | PackHigher (/Lower) | ok |
| P-PACK-04 | pack, block | block/packed store | ok / v2 (R8) |
| P-GATH-01..03 | index, mem | `vgather*` / `vselr` | v2 |
| P-NZ-01..02 | nz | `vsstb` | v2 |
| P-NZ-03 | pack + nz | cast + ND→NZ | v2 |
| P-ID-01..03 | contiguous | KeepLive / convert controls | ok |

---

## 4. Locked TileKernels (TK-*)

| ID | Layouts | ISA / notes | Status |
|----|---------|-------------|--------|
| TK-MHC-01/02 | expand | `vload(dist=brc)` vs `vdup` | ok |
| TK-MHC-03 | contiguous + stages | R0/R9 stack guard | ok |
| TK-MOE-01 | vl_pack(g=1) | VL64 schedule | ctrl |
| TK-MOE-02 | vl_pack(g=2) | VL128 packing | ctrl |
| TK-MOE-03 | contiguous / hist | `vdhist` | ctrl |
| TK-SWI-01 | contiguous, pack | KeepLive / width | ok |

---

## 5. Catalog completeness checklist

| Item | In types | In morphs | In YAML | Notes |
|------|:--------:|:---------:|:-------:|-------|
| contiguous / intlv / dintlv / pack / unpack | ✓ | ✓ | ✓ | |
| compact / expand / vlane_32B | ✓ | ✓ | ✓ | 32B group rule |
| part / parity | ✓ | PartConvert | ✓ | R6 |
| index | ✓ | Gather/Scatter | ✓ | R7 |
| nz / mem_nz | ✓ | ToNZ/FromNZ | ✓ | R8 |
| vl_pack(g) | ✓ | VlPack | ✓ | schedule |
| NORM / DINTLV / INTLV / UNPK / PK / BRC / BRC_BLK / E2B | ✓ | ✓ | ✓ | |
| group LD/ST / block_stride | ✓ | ✓ | ✓ | |
| `vsstb` | ✓ | ✓ | ✓ | |
| `vldsx2` / `vstsx2` | ✓ | ✓ | ✓ | |
| `vcg*` + 32B | ✓ | ✓ | ✓ | |
| `vdup` / `vdupv` / `vbrc` / `vselr` / `vsel` | ✓ | ✓ | ✓ | |
| UNPK4 / PK4 / PackHigher/Lower | ✓ | ✓ | ✓ | |
| `vgather*` / `vgatherb` / `vscatter` / `vci` | ✓ | ✓ | ✓ | |
| `vdhist` | ✓ | — | ✓ | MoE control |
| `vgroup_bcast` / `vcg*_bcast` | — | — | proposed | B2; not current ISA |
| StageSplit | — | missing | missing_compiler | documented gap |
| Expand_masked_recompute | — | missing | missing_lowering | documented gap |

**Locked-set gap count: 0** (compiler/proposed items are documented, not omitted).

---

## 6. How to re-verify

1. Diff locked IDs in `benchmark_catalog.md` §§3–6 against §2–4 above.
2. For each new ID: list layouts + ISA; require rows in `layout_types.md` + `isa_op_catalog.yaml`.
3. Reject “covered by analogy” — every named op in the benchmark column must appear in YAML `logical` or `lowers_to`.
