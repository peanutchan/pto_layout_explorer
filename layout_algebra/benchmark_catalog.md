# Layout Algebra Benchmark Catalog

**Status:** locked v0 benchmark set (2026-08-08)  
**Consumers:** Output A lowering coverage + CA calibration; Output B1/B2 HW exploration  
**Corpus:** TileLang Ascend quant CI/regression + representative `pto-vmi/dsl` cases

This is the common evidence set. A lowering or HW claim is not accepted from an
isolated microbenchmark: it must name a benchmark ID below, its algebra rule,
all legal catalog candidates, and the cost/measurement evidence.

---

## 1. What “prove min cost” means

Benchmark results alone cannot prove minimum cost. The proof has two layers:

1. **Formal, per benchmark**
   - infer the producer and consumer layout constraints;
   - enumerate the finite legal lowering set `Legal(b)`;
   - reject candidates that violate shape, dtype, mask, group, or ISA rules;
   - calculate `argmin_{p ∈ Legal(b)} Cost(p, TargetCaps)`.
2. **Empirical, across the benchmark set**
   - compile every available candidate;
   - check semantic equivalence;
   - compare CA/msprof rank with the predicted rank;
   - calibrate TargetCaps if the order differs.

Therefore the supported claim is:

> The chosen lowering is locally minimum-cost within the enumerated legal
> catalog under calibrated TargetCaps.

It is **not** a proof of globally optimal loop scheduling or kernel latency.

### Required evidence per benchmark

| Field | Requirement |
|-------|-------------|
| Logical pattern | Op graph before physical layout choice |
| Rule | Algebra rule IDs in §2 |
| Legal candidates | Complete finite set for the covered rule |
| Validity witness | AcceptedLayouts + morph composition + mask/pad condition |
| Cost witness | Symbolic score and selected `argmin` |
| Lowering witness | Lowered VPTO/MI instruction counts / dist modes |
| Measurement witness | CA/msprof cycles, IPC/EPC, LSU/RVECEX counts |
| Status | `formal-only`, `seed-ranked`, or `ca-validated` |

---

## 2. Algebra rule IDs

| Rule | Logical edge | Legal current-ISA realizations | Key validity condition |
|------|--------------|--------------------------------|------------------------|
| **R0 KeepLive** | same-layout producer → consumer | identity contiguous | same layout and dtype; register budget fits |
| **R1 ScalarBcast** | one scalar → all lanes | `vdup`; BRC load if memory-resident | one value, not one value per group |
| **R2 GroupReduce** | grouped lanes → compact partials | `vcg*`; fold+`vcg*`; materialize+reduce | `C·sizeof(T)` is 32B-aligned for direct `vcg*` |
| **R3 GroupExpand** | compact group partials → grouped lanes | UB compact ST+BRC/E2B LD; `vselr`; `vbrc` catalog path; masked recompute | same `G`, pad masked, consumer group map preserved |
| **R4 DintlvIntlv** | interleaved memory ↔ parity registers | LSU DINTLV/INTLV; NORM+EXU shuffle | even/odd bijection, supported width |
| **R5 PackUnpack** | compute width ↔ narrow memory width | LSU PK/UNPK; EXU pack/unpack | width/radix supported; packed mask/address correct |
| **R6 PartConvert** | parity/PART lanes ↔ widened values | PART conversion; DINTLV+convert | lane-to-part map preserved |
| **R7 Gather** | indexed logical lanes → register | `vselr`; `vgather*`; materialize | indices in range and index layout accepted |
| **R8 StrideNZ** | logical tile → strided/NZ memory | block/repeat stride; `vsstb`; host transform | affine address map preserved |
| **R9 StageBoundary** | producer/consumer layout conflict | KeepLive+EXU morph; MaterializeBoundary+LSU morph; split VF | same value/mask across cut; lifetime legal |

Proposed HW candidates extend `Legal(b)`; they do not replace the current-ISA
set: **H1** `vgroup_bcast`, **H2** fused `vcg*_bcast`, **H3** multi-VLane
group reduce.

---

## 3. TileLang Ascend quant set

### 3.1 Current main CI / regression (not one case)

Main-repo CI already has a **quant surface**, not a single per-token entry.
Treat it as three layers:

| Layer | What CI covers today | Role for layout algebra |
|-------|----------------------|-------------------------|
| **A. VF cast / quant producers** | per-token cast + SimdVF dtype cast matrix | primary R0/R1/R5 evidence |
| **B. Quant consumers / gemm** | fp8/fp4 blockscaled gemm, fp8 gemm, fp8 vecadd | consumer layout / fractal / pack interaction |
| **C. MoE / MHC layout-adjacent** | topk_gate, group_count, MHC copy helpers in examples | VL packing / BRC / histogram controls; full MHC+MoE matrix lives in TileKernels-vmi (§6) |

#### 3.1.A VF cast / quant producers (locked)

| ID | File / registration | Configs exercised today | Logical pattern | Rules |
|----|---------------------|-------------------------|-----------------|-------|
| **Q-CI-PT-01** | `example_simdvf_per_token_cast_to_fp8.py`; correctness `test_per_token_cast_to_fp8.py`; perf `ascend_simdvf_per_token_cast_to_fp8` | correctness + perf at **8192×8192** | single SimdVF: `vcmax` → in-reg `vdupv` → apply → `PK4_B32` | R0,R1,R5 |
| **Q-CI-PT-02** | `example_simtvf_per_token_cast_to_fp8.py`; same test + perf `ascend_simtvf_per_token_cast_to_fp8` | correctness + perf at **8192×8192** | SimtVF fragment reduce/scale/apply | R0,R1,R5 |
| **Q-CI-CAST-*** | `testing/ascend/language/test_tilelang_ascend_simdvf_cast.py` | **16** parametrized dtype pairs (`CASES`) | SimdVF width morph: UNPK/PK/`PK4`/`UNPK4` + `vcvt` | R5,R6 |

**Important:** Q-CI-PT-01 is one CI *entry*, but the kernel already encodes
**multiple legal tile packings** via `group_block ∈ {8,16,32,64}` selected from
`ceildiv(N,128)`. CI currently only hits the 8192×8192 packing (`group_block=64`).
For algebra/CA, expand at least:

```text
N ∈ {1024, 2048, 4096, 8192}   # group_block = 8 / 16 / 32 / 64
M divisible by blk_m = 128 / group_block
```

That turns the single SimdVF CI entry into a **4-shape producer matrix**
without waiting for VMI worktree ports.

Legal candidates / min-cost obligations:

| ID | Current lowering | Legal candidates | Min-cost claim |
|----|------------------|------------------|----------------|
| Q-CI-PT-01 | KeepLive + `vdupv` + `PK4_B32` | `{vdupv, scalar BRC roundtrip}`; pack vs EXU pack+NORM | KeepLive wins when scalar stays live; PK4 wins on store |
| Q-CI-PT-02 | fragment-local scale | no VMI stage boundary forced | control: algebra must not insert UB materialize |
| Q-CI-CAST-* | explicit UNPK/PK/`PK4`/`UNPK4` by dtype | LSU pack/unpack vs EXU pack | each dtype pair has finite AcceptedLayouts; assert selected dist mode |

#### 3.1.B Quant consumers already in CI

These are not VF stage-boundary cases, but they are CI-quant and must not be
ignored when scoring pack / fractal / NZ interactions:

| ID | Source | Configs | Rules |
|----|--------|--------:|-------|
| **Q-CI-BS-FP8-*** | `examples/ascend/test_blockscaled_gemm.py` | ≥4 fp8 shapes (4096/8192 × L0/L1) | R5,R8 consumer |
| **Q-CI-BS-FP4-*** | same file | ≥5 fp4 / byte-view / SF-transpose variants | R5,R8 consumer |
| **Q-CI-GEMM-FP8** | `examples/ascend/test_gemm.py` (`test_gemm_auto_fp8`, `_pto`) | 2 | R5 consumer |
| **Q-CI-VEC-FP8** | `examples/ascend/test_fp8_vecadd.py` | 5 widths (`num_fp8_per_thread` 16..1) | R0/R5 control |
| **Q-CI-PERF-BS** | perf entry `ascend_blockscaled_gemm` | 1 perf regression entry | consumer perf anchor |

#### 3.1.C CI registration summary

| CI channel | Quant-related entries |
|------------|-----------------------|
| Correctness pytest (`examples/ascend` + `testing/ascend`) | Q-CI-PT-01/02, Q-CI-CAST-*(16), blockscaled fp8/fp4 suite, gemm fp8, fp8 vecadd |
| Perf regression (`regression_example_ascend.py`) | `ascend_simdvf_per_token_cast_to_fp8`, `ascend_simtvf_per_token_cast_to_fp8`, `ascend_blockscaled_gemm` |

So: **CI quant ≠ 1 case**. The layout-algebra locked producer set starts from
Q-CI-PT-01/02 + the 16 cast pairs, then expands PT-01 across legal
`group_block` shapes. VMI stage-boundary kernels remain worktree candidates
(§3.2), not main CI.

### 3.2 VMI quant candidates to promote into regression

These live in the `tilelang-combined-store-atomic-rewrite` worktree today and
are not mislabeled as main CI.

| ID | File / measured shape | Logical pattern | Current lowering | Rules | Legal candidates / min-cost obligation |
|----|-----------------------|-----------------|------------------|-------|-----------------------------------------|
| **Q-VMI-01** | `.../quant/per_token_cast_vmi.py`, 8192×2048 | load → group amax → compact reciprocal → grouped expand → apply → fp8 pack | 2 SimdVF; compact `recip_ub` ST + BRC LD (`G=8`) | R2,R3,R5,R9 | `{same-VF vbrc/vselr, compact ST+BRC/E2B LD, split-VF materialize}`; include split penalty and live pressure |
| **Q-VMI-02** | `.../quant/per_block_cast_vmi.py`, production shapes in `bench_results.md` | block amax (32) → reciprocal → grouped expand → apply | same-VF phase boundary; compact ST+BRC LD (`G=4`) | R2,R3,R9 | same candidate set, but `extra_vf=0`; prove whether LSU morph beats EXU slide |
| **Q-VMI-03** | `.../quant/cast_back_vmi.py`, 8192×2048 bf16 | load fp8 + compact scales → grouped expand → convert/multiply → store | compact scale load + in-reg `vbrc` (`G=8`); ASC twin uses E2B | R3,R5,R9 | `{compact LD+vbrc, direct E2B LD, vselr}`; direct E2B should win if scale already memory-resident |
| **Q-VMI-04** | `.../quant/per_token_cast_and_cast_back_vmi.py`, 8192×2048 | Q-VMI-01 followed by Q-VMI-03 | independent quant/dequant stages | R2,R3,R5,R9 | end-to-end guard: local wins must not regress total round-trip |

Existing measured anchors (`quant/bench_results.md`):

| ID | VMI / ASC | Interpretation |
|----|-----------|----------------|
| Q-VMI-01 | **0.964×** | extra conversion gap; layout path near parity |
| Q-VMI-03 | **1.067×** | current VMI cast-back faster on measured shape |
| Q-VMI-04 | **0.993×** | end-to-end parity |
| Q-VMI-02 | **~0.85–0.88×** | calibration priority; algorithm + layout gaps |

---

## 4. `pto-vmi/dsl` locked representative set

The full corpus has **149 kernel directories / 370 DSL files / 133 real-shape
cases**. The README reports **147 active families and 281/281 simulator tests**;
`performance_analysis_0804.md` has **147 CCE rows / 142 with DSL measurements**.
The locked set below is intentionally stratified by algebra rule; the full
corpus remains the regression expansion set.

Pattern inventory from the corpus audit:

| Pattern | Approximate DSL files |
|---------|----------------------:|
| explicit DINTLV/INTLV | 20 |
| BRC/E2B or grouped compact→expand | 17 (+ broadcast-after-reduce families) |
| PK/UNPK/width conversion | 22 |
| gather / vselr | 20 |
| block_stride / NZ | 12 |
| documented host layout workaround | ~23 |

### 4.1 Broadcast / grouped reduce / quant

| ID | DSL benchmark | Pattern and current morph | Rules | 0804 CCE→DSL evidence | Min-cost obligation |
|----|---------------|---------------------------|-------|-----------------------|---------------------|
| **P-BRC-01** | `BrcAddKernel_real_f32_Rows_128_Cols_64.py` | memory scalar → `vload(dist_mode="brc")` → add | R1 | 182→183 cyc, +1% | compare BRC load vs scalar load+`vdup`; memory-resident scalar may favor BRC |
| **P-BRC-02** | `BlkScaleMulKernel/BlkScaleMulKernel_real_f16_Rows_128_Cols_128.py` | 16 compact scales → one hoisted `vlds(..., BRC_BLK)` → KeepLive across 128 row multiplies | R0,R3 | 246→183 cyc, -26% | compare hoisted BRC_BLK with per-row reload, EXU expand, and host tile; measured row is valid positive device-side evidence |
| **P-BRC-03** | `BlkScaleMulKernel/BlkScaleMulKernel_case1_half_Rows_1_Cols_128.py` | host pre-tiles 16 scales to 128 → NORM load | R3 | no separate 0804 row | historical workaround/control; never attribute P-BRC-02's -26% result to this changed input contract |
| **P-BRC-04** | `VFComputeScaleMXFP4VfKernel/VFComputeScaleMXFP4VfKernel_real_float_Rows_128_Cols_64.py` | memory-resident compact max → hoisted BRC load → scale apply | R1,R3,R9 | 219→216 cyc, -1% | boundary-style BRC anchor; compare KeepLive/EXU only when producer is fused into same VF |
| **P-RED-01** | `AmaxPerBlockKernel/AmaxPerBlockKernel_real_bf16_Rows_128_Cols_128.py` | NORM loads + f32 convert + masks/vsel + four `vcmax` + sparse stores | R2,R6 | 329→1488 cyc, +352% | **negative anchor:** current workaround is not min-cost; compare direct VLane `vcgmax`/group reduction |
| **P-RED-01B** | `AmaxPerBlockKernel/AmaxPerBlockKernel_case2_bf16_Rows_16.py` | DINTLV load → vmax → `vcmax(group=8)` → compact f32 store | R2,R4,R6 | compile/simulator probe; no matching 0804 row | direct grouped-lowering witness; do not mix its implementation with P-RED-01's measured row |
| **P-RED-02** | `RowMaxKernel/RowMaxKernel_real_float_Rows_128_Cols_64.py` | full row max → scalar result | R1,R2 | 358→477 cyc, +33% | fold+`vcmax` vs materialize; scalar broadcast only if consumed |
| **P-QUANT-01** | `FlatQuantExpMaxDintlvB16VfKernel/FlatQuantExpMaxDintlvB16VfKernel_real_half_Rows_128_Cols_256.py` | DINTLV + grouped max/exp quant preparation | R2,R4,R6 | 579→576 cyc, -1% | prove LSU DINTLV + group reduce is min among NORM+shuffle alternatives |
| **P-QUANT-02** | `DynamicMxQuantDintlvB32VfKernel_real_float_Rows_128_Cols_128.py` | DINTLV → scale parity streams → INTLV store | R4 | 469→494 cyc, +5% | compare LSU pair vs NORM+`vdintlv/vintlv` |
| **P-QUANT-03** | `QuantMaxVfKernel/QuantMaxVfKernel_real_uint8_Rows_128_N_256.py` | quant max/reduce/convert path | R2,R5,R6 | 1774→1364 cyc, -23% | separate reduction and width-morph costs |
| **P-QUANT-04** | `quantKernel_real_half_interleaved_Rows_128_Cols_128.py` | f16 load→f32 compute→f16 store; current port abstracts interleave | R0,R5,R6 | 1820→367 cyc, -80% | verify legal width layout and ensure measured win is not from changed input contract |

### 4.2 Interleave / pack / width conversion

| ID | DSL benchmark | Pattern and current morph | Rules | 0804 evidence | Min-cost obligation |
|----|---------------|---------------------------|-------|---------------|---------------------|
| **P-INT-01** | `deintlvF16Kernel_case1_half_Cols_256.py` | DINTLV LD → two scales → INTLV ST | R4,R5 | family 99→55 cyc, -44% | LSU fused morph vs NORM+EXU de/intlv+pack |
| **P-INT-02** | `ChannelSplitMergeKernel_case1_float_Cols_128.py` | channel split → parity compute → merge | R4 | 72→55 cyc, -24% | infer DINTLV/INTLV from logical channel ops; no redundant ensure-layout |
| **P-INT-03** | `AntiMxQuantDintlvB8VfKernel_real_uint8_Rows_128_Cols_512.py` | B8 DINTLV load → separate even/odd stores | R4 | 422→422 cyc, 0% | direct DINTLV is baseline; NORM+shuffle must not be selected |
| **P-INT-04** | `Vldsx2Vstsx2Kernel/Vldsx2Vstsx2Kernel_real_f32_Rows_128_Cols_64.py` | paired DINTLV/INTLV transport | R4 | 432→317 cyc, -27% | direct LSU morph and issue pairing |
| **P-PACK-01** | `B2ToB1CastKernel/B2ToB1CastKernel_real_half_Rows_128_Cols_64.py` | f16→i8 narrow + packed store | R5,R6 | 770→728 cyc, -5% | PK store vs EXU pack+NORM |
| **P-PACK-02** | `B4ToB1CastKernel/B4ToB1CastKernel_real_float_int8_Rows_128_Cols_64.py` | f32→i8 radix-4 narrow | R5,R6 | 751→733 cyc, -2% | PART/radix conversion + PK4 legality and cost |
| **P-PACK-03** | `PackHigherKernel/PackHigherKernel_real_u32_Rows_128_Cols_256.py` | u32→u16 upper-half pack | R5,R6 | 792→294 cyc, -63% | prove selected PART/pack path; inspect asymmetry with PackLower |
| **P-PACK-04** | `WeightQuantBmmV2BlockStoreVfKernel/WeightQuantBmmV2BlockStoreVfKernel_real_uint8_Rows_128_Cols_256.py` | u8/block quant store | R5,R8 | 179→179 cyc, 0% | packed/block store baseline |

### 4.3 Gather / stride / NZ (v2+ controls)

| ID | DSL benchmark | Pattern and current morph | Rules | 0804 evidence | Min-cost obligation |
|----|---------------|---------------------------|-------|---------------|---------------------|
| **P-GATH-01** | `DynamicBlockMxQuantGatherVfKernel/DynamicBlockMxQuantGatherVfKernel_real_float_Rows_128_Cols_64.py` | indexed block quant gather | R7 | 573→573 cyc, 0% | `vselr` vs `vgather*` vs materialize under index reuse |
| **P-GATH-02** | `MaskedGatherKernel/MaskedGatherKernel_real_float_Rows_128_Cols_64.py` | predicated gather | R7 | 262→263 cyc, 0% | index + predicate layout validity |
| **P-GATH-03** | `SwiGluGradGatherVfKernel/SwiGluGradGatherVfKernel_real_float_Rows_256_SrcSize_128_DstSize_64.py` | production gather + arithmetic | R7 | 1877→1845 cyc, -2% | ensure microbenchmark choice survives real compute context |
| **P-NZ-01** | `Fa2VsstbNzStoreKernel/Fa2VsstbNzStoreKernel_case1_float_128x64_nz.py` | strided/NZ epilogue store | R8 | family 279→439 cyc, +57% | `vsstb`/block-stride vs explicit transpose/materialize |
| **P-NZ-02** | `Fa4VsstbNzStoreKernel/Fa4VsstbNzStoreKernel_case1_float_128x64_nz.py` | wider strided/NZ epilogue | R8 | family 276→438 cyc, +59% | same, different width/fan-out |
| **P-NZ-03** | `CastNd2nzKernel/CastNd2nzKernel_case1_half_M_64_N_128.py` | cast + ND→NZ | R5,R8 | family 618→627 cyc, +1% | width morph composition with affine NZ map |

### 4.4 KeepLive controls

| ID | DSL benchmark | Pattern | Rule | 0804 evidence | Purpose |
|----|---------------|---------|------|---------------|---------|
| **P-ID-01** | `AdamApplyOneAssignVfKernel/AdamApplyOneAssignVfKernel_real_float_Rows_128_Cols_64.py` | contiguous elementwise chain | R0 | 313→313 cyc, 0% | identity/KeepLive control |
| **P-ID-02** | `B4ToB2CastKernel/B4ToB2CastKernel_real_float_half_Rows_128_Cols_64.py` | simple f32→f16 convert | R0,R6 | 220→220 cyc, 0% | conversion control without rich layout |
| **P-ID-03** | `VmulscvtKernel/VmulscvtKernel_real_float_Rows_128_Cols_64.py` | multiply + convert | R0,R6 | 220→221 cyc, 0% | fused compute/convert control |

---

## 5. Coverage of algebra rules by locked set

| Rule | Quant IDs | PTO DSL IDs | Current coverage |
|------|-----------|-------------|------------------|
| R0 KeepLive | Q-CI-PT-01/02, TK-MHC-01/02, TK-MOE-01, TK-SWI-01 | P-ID-01/02/03, P-QUANT-04 | covered |
| R1 ScalarBcast | Q-CI-PT-01/02, TK-MHC-01/02 | P-BRC-01, P-RED-02 | covered |
| R2 GroupReduce | Q-VMI-01/02 | P-RED-01/01B/02, P-QUANT-01/03 | covered, but real-shape direct-vs-workaround comparison missing |
| R3 GroupExpand | Q-VMI-01/02/03/04 | P-BRC-02/03/04 | covered for explicit BRC; auto selection remains missing |
| R4 DintlvIntlv | — | P-RED-01, P-QUANT-01/02, P-INT-01..04 | covered |
| R5 PackUnpack | Q-CI-PT-01, Q-CI-CAST-*, Q-VMI-01/03/04 | P-QUANT-03/04, P-PACK-01..04, P-NZ-03 | covered |
| R6 PartConvert | Q-VMI-03 | P-RED-01, P-QUANT-03/04, P-PACK-01..03 | covered |
| R7 Gather | — | P-GATH-01..03 | v2+ control |
| R8 StrideNZ | — | P-PACK-04, P-NZ-01..03 | v2+ control |
| R9 StageBoundary | Q-VMI-01..04 | P-BRC-04 | **thin and not compiler-owned** |

The immediate benchmark gap is not another contiguous kernel. It is a generated
variant matrix for **R3+R9**:

```text
{per_token, per_block, cast_back, BlkScaleMul, VFComputeScaleMXFP4}
× {KeepLive+vbrc, KeepLive+vselr, compact-ST+BRC/E2B-LD, split-VF}
× {G=2,4,8,16 where legal}
```

---

## 6. Expansion matrix (TileKernels-vmi: quant + MHC + MoE)

The locked IDs above are the proof set. The full ASC→VMI harness matrix in
`/home/happybot/projects/TileKernels-vmi/scripts/config_matrix.py` (see also
`kernel_coverage.md`) is **quant + MHC + MoE**, not quant alone:

| Family | Kernel | Total configs | VMI supported | Primary algebra coverage |
|--------|--------|--------------:|--------------:|--------------------------|
| **quant** | per_token_cast | **130** | 26 | R2/R3/R5/R9, G=8 |
| **quant** | per_channel_cast | **48** | 4 | reduce/scale spill + pack |
| **quant** | per_block_cast | **64** | 16 | R2/R3/R5/R9, G=4 |
| **quant** | cast_back | **8** | 8 | R3/R5/R9, G=8 |
| **quant** | per_token_cast_and_cast_back | **24** | 6 | both stage boundaries |
| **quant** | per_block_cast_lossless | **3** | 0 | VMI TODO / negative coverage |
| **quant** | swiglu_forward | **32** | 16 | MoE-epilogue; KeepLive / width morph (no fused e4m3 yet) |
| **quant** | swiglu_backward | **32** | 16 | same + recompute; psum/experts still TODO |
| **mhc** | post (`post_fwd`/`post_bwd`) | **16** | 16 | R1 ScalarBcast (`dist_mode='brc'` on mix scalars) + R0 |
| **mhc** | pre_apply_mix | **14** | 14 | BRC / mix apply; bwd still has ASC gap rows |
| **mhc** | multilayer_recompute | **10** | 10 | end-to-end MHC stack; large ASC gap (layout + schedule) |
| **moe** | topk_gate | **18** | 18 | VL packing g=1/2 (not group-broadcast Compact↔Expand) |
| **moe** | group_count | **6** | 6 | histogram / `vdhist` control |

The full matrix has **405 configurations** (matches `kernel_coverage.md`).
Sources live under `TileKernels-vmi/tile_kernels_vmi/{quant,mhc,moe}/`.

### 6.1 Locked TileKernels representatives (beyond Q-VMI-01..04)

Promote these as proof/control IDs so MHC/MoE are not only heatmap rows:

| ID | Kernel / config | Rules | Obligation |
|----|-----------------|-------|------------|
| **TK-MHC-01** | `mhc/post_vmi.py` post_fwd, 8192×7168, mhc=4 | R0,R1 | prove memory-resident mix scalars favor `vload(dist='brc')` over scalar+`vdup` under KeepLive pressure |
| **TK-MHC-02** | `mhc/pre_apply_mix_vmi.py` pre_apply_mix_fwd, 8192×7168 | R0,R1 | same BRC policy on apply-mix path |
| **TK-MHC-03** | `mhc/multilayer_recompute_vmi.py`, H=4096/7168 | R0,R9 | stack guard: local morph wins must not explode end-to-end (current ~0.3× ASC) |
| **TK-MOE-01** | `moe/topk_gate_vmi.py` T=4001 E=384 K=9 g=1 | R0 | VL64 ASC-parity control |
| **TK-MOE-02** | same, g=2 (VL128 packing) | R0 / packing | prove g=2 schedule is legal and min-cost among `{g=1,g=2}` for that rooftop |
| **TK-MOE-03** | `moe/group_count_vmi.py` T=4001 E=72 K=9 | control | histogram path; not Compact↔Expand |
| **TK-SWI-01** | `quant/swiglu_forward_vmi.py` bf16 4001×3584, no psum | R0,R5 | MoE epilogue KeepLive/width; fused e4m3 still TODO |

Output A first proves/calibrates on locked IDs (Q-CI + Q-VMI + P-* + TK-*),
then runs supported TileKernels rows as the regression heatmap. Output B1
reports projected HW value over these rows, not merely over one G=8 quant case.

The main-repo VMI quant/MHC/MoE kernels are not all in CI. Main CI already
covers a multi-entry quant surface (Q-CI-PT-01/02, Q-CI-CAST-*×16,
blockscaled/gemm/fp8 vecadd) plus some MoE examples; full MHC+MoE+swiglu
coverage is the TileKernels-vmi harness. Promoting Q-VMI-01..04 / TK-* and
wiring supported matrix rows are explicit deliverables, not assumptions.

---

## 7. Per-benchmark proof worksheet

For each locked benchmark `b`:

```text
1. Logical graph:
     G_b = (ops, logical shapes, dtype, masks, groups)

2. Constraints:
     C_b = intersection AcceptedLayouts(op_i)

3. Legal lowering set:
     Legal(b) = {p in rule catalog | p satisfies C_b and TargetCaps.present}

4. Validity:
     compose(morphs(p)) == logical index map of G_b
     and masks/padding do not expose invalid lanes

5. Cost:
     p* = argmin_{p in Legal(b)} Cost(p, TargetCaps)

6. Lowered assertion:
     expected dist modes, #MI by class, no forbidden EXU shuffle/copy

7. CA validation:
     rank_CA(Legal(b)) == rank_Cost(Legal(b))
```

Any missing candidate means **no min-cost proof yet**. Any CA rank mismatch means
**TargetCaps is not calibrated yet**, not that the algebra validity failed.

---

## 8. How Output A and B use this exact set

### Output A

- coverage matrix is reported by **benchmark ID × rule**, not only morph totals;
- CA calibration uses all current-ISA candidate variants for R1–R6;
- controls P-ID-01..03 catch over-materialization;
- P-GATH/P-NZ remain v2+ but expose catalog incompleteness.

### Output B1

HW candidates are scored against the same benchmark set:

| HW candidate | Direct benchmark IDs |
|--------------|----------------------|
| H1 `vgroup_bcast` | Q-VMI-01/02/03/04, P-BRC-02 |
| H2 fused `vcg*_bcast` | generated direct-apply consumer from P-RED-01B; **not** Q-VMI quant with intervening reciprocal |
| H3 multi-VLane group reduce | P-RED-01/01B, P-QUANT-01/03 with wider legal C variants |

B1 must report **weighted coverage** (how many dynamic instances / corpus
families benefit), not only the largest single-case speedup. B2 re-runs these
same IDs after Output A calibrates TargetCaps.

