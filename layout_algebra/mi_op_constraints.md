# MI op constraints (dtype × I/O layout)

**Status:** Layer 1 definition  
**Machine twin:** [`mi_op_constraints.yaml`](mi_op_constraints.yaml)  
**Morph-facing subset:** [`isa_op_catalog.md`](isa_op_catalog.md) / [`.yaml`](isa_op_catalog.yaml)  
**Target:** Ascend950PR_9599 (A5)  
**Sources:** PTOAS-vmi `micro-isa/*` + `vmi-isa/*` (see YAML `sources`)

This catalog covers **all known MI / VMI vector ops**, grouped by class, with:

| Field | Meaning |
|-------|---------|
| `dtypes` / `dtype_matrix` | Legal element types (in → out when they differ) |
| `in_layout` / `out_layout` | AcceptedLayouts for inputs and produced outputs |
| `category` | A passthrough / B rewrite / C contiguous-required |
| `group_rule` / `illegal` | Extra predicates (esp. 32B VLane) |

Cost is **out of scope**. The solver may only select paths where every op is legal here.

---

## 0. Layout policy (shared)

| Category | Input layouts | Output |
|----------|---------------|--------|
| **A** passthrough | Any register layout; multi-input sides **same** (or one expand/scalar broadcast-compatible) | Same as primary input |
| **B** rewritable | Op AcceptedLayouts (PART / pack / intlv / vlane / …) | Op natural layout |
| **C** contiguous-required | Must materialize to `contiguous` first | Contiguous unless noted |

**32B VLane rule (vcg\*):** `C · sizeof(T) % 32 == 0`.  
**LD/ST mutual exclusion:** `{dist_mode}` ⊥ `{group}` ⊥ `%block_stride`.

**Dtype set shortcuts** (full expansion in YAML `dtype_sets`):

| Alias | Types |
|-------|-------|
| `b8` | i8/ui8/si8, fp8_e4m3/e5m2 |
| `b16` | i16/ui16/si16, f16, bf16 |
| `b32` | i32/ui32/si32, f32 |
| `reduce_a5` | i8–i32, f16, f32 (**not bf16**) |
| `arith_bin` | i8–i64, f16, bf16, f32 |

---

## 1. Load / Store (dist families)

Grouped by MI family; B\* from element width.

| Family | Widths | In layout | Out layout | Cat |
|--------|--------|-----------|------------|-----|
| `vlds` NORM | any | mem contig/pad | contiguous | A |
| `vlds` BRC_B* | b8/b16/b32 | mem | expand | B |
| `vlds` BRC_BLK | any | mem (compact view) | expand | B |
| `vlds` E2B_B* | b16/b32 | mem (compact view) | expand | B |
| `vlds` UNPK_B* | b8/b16/b32 | mem | unpack/contig | B |
| `vlds` UNPK4 | b8 | mem | unpack | B |
| `vlds` US/DS_B* | b8/b16 | mem | expand/compact | B |
| `vlds` SPLT2CHN_B* | b8/b16 | mem/intlv | parity | B |
| `vldsx2` DINTLV*/BDINTLV | b8/b16/b32 | mem | deinterleave | B |
| `vsts` NORM_B* | b8/b16/b32 | contiguous | mem | A |
| `vsts` PK_B* | b16/b32/b64 | contig/pack | mem | B |
| `vsts` PK4_B32 | b32 | contiguous | packed b8 mem | B |
| `vsts` 1PT_B* | b8/b16/b32 | compact | mem (lane0) | B |
| `vsts` MRG*CHN | b8/b16 | parity/intlv | mem | B† |
| `vstsx2` INTLV_B* | b8/b16/b32 | deintlv | mem | B |
| `vsstb` / `vsldb` | b8/b16/b32 | contig ↔ block/NZ | NZ/block | B |
| `{group=C}` LD/ST | b8/b16/b32 | stride/compact | compact/contig | B |

† MRG\*CHN: surface retained; A5 validation still reports unsupported.

---

## 2. Elementwise binary

**Layout:** Category A — same layout both sides (or broadcast-compatible).

| Op | Dtypes | Illegal / notes |
|----|--------|-----------------|
| `vadd` / `vsub` | i8–i64, f16, bf16, f32 | types must match |
| `vmul` | i16–i32, f16, bf16, f32 | **not** i8/ui8 |
| `vdiv` | f16, f32 | no int; bf16 not listed |
| `vmax` / `vmin` | i8–i32, f16, bf16, f32 | |
| `vmadd` | f16, bf16, f32 | MI fused |
| `vand`/`vor`/`vxor`/`vshl`/`vshr` | all integer | |
| `vaddc`/`vsubc` | i32/ui32 | carry + b32 mask |

---

## 3. Elementwise unary / activation

**Layout:** Category A — passthrough.

| Op | Dtypes | Notes |
|----|--------|-------|
| `vabs` / `vneg` | i8–i32, f16, f32 | bf16 **gap** on A5 unary list |
| `vrelu` | si32/i32, f16, f32 | |
| `vexp` / `vln` / `vsqrt` | f16, f32 | |
| `vnot` | all integer | |

---

## 4. Vector–scalar

**Layout:** Category A — vector layout unchanged; scalar is not a layout.

| Op | Dtypes | Notes |
|----|--------|-------|
| `vadds`/`vmuls`/`vmaxs`/`vmins` | si/ui 8–32, f16, bf16, f32 | `vmuls*` family inferred where doc omits |
| `vshls`/`vshrs` | all integer | shift amount **i16** |
| `vaddcs`/`vsubcs` | i32/ui32 | |

---

## 5. Compare / select

| Op | In → Out | Layout | Notes |
|----|----------|--------|-------|
| `vcmp` / `vcmps` | data → mask | same data layout; mask width = elem width | modes eq/ne/lt/… |
| `vsel` | mask + 2 vec → vec | Category A same layout | |
| `vselr` | vec + index → vec | contig/expand | legalize gaps on some stacks |

---

## 6. Broadcast

| Op | In → Out | Layout | Notes |
|----|----------|--------|-------|
| `vdup` / `vdupv` | scalar/compact → expand | A | prefer over UB BRC for 1 scalar |
| `vbrc` `{group=C}` | compact → expand | A ungrouped / B grouped | lowers via BRC_BLK / `vselr` / masked recompute |

---

## 7. Reduce

| Op | Dtypes | In → Out | Constraint |
|----|--------|----------|------------|
| `vcadd`/`vcmax`/`vcmin` | i8–i32, f16, f32 | contig → compact | unaligned group → Cat C |
| `vcbmax`/`vcbmin` | same | contig → compact | index lane |
| `vcpadd` | f16, f32 | contig → contig | prefix |
| `vcgadd`/`vcgmax`/`vcgmin` | i8–i32, f16, f32 | **vlane_32B** → compact | 32B rule mandatory |

**bf16 reduce:** not on A5 micro-isa list → **illegal until proven**.

---

## 8. Convert / width

### `vcvt` dtype matrix (A5)

| src \ dst | ui8 | si8 | ui16 | si16 | ui32 | si32 | si64 | f16 | f32 | bf16 |
|-----------|:---:|:---:|:----:|:----:|:----:|:----:|:----:|:---:|:---:|:----:|
| ui8 | | | Y | | Y | | | Y | | |
| si8 | | | | Y | | Y | | Y | | |
| ui16 | Y | | | | Y | | | | | |
| si16 | Y | | | | Y | Y | | Y | Y | |
| ui32 | Y | | Y | Y | | | | | | |
| si32 | Y | | Y | Y | | | Y | | Y | |
| si64 | | | | | | | | | | |
| f16 | Y | Y | | Y | | Y | | | Y | |
| f32 | | | | Y | | Y | Y | Y | | Y |
| bf16 | | | | | | Y | | Y | Y | |

**Layouts:** Category B — may use `PART_EVEN/ODD` / `PART_P0..P3`; width morphs compose with pack/unpack / PK4 / UNPK4.

Also: `vinterpret_cast` (A, same bitwidth), `vtrc` (f16/bf16/f32), EXU `vpack`/`vsunpack`/`vzunpack`.

---

## 9. Rearrange (in-register)

| Op | In → Out | Widths |
|----|----------|--------|
| `vintlv` / `vintlvv2` | contig → interleave | b8/b16/b32 |
| `vdintlv` / `vdintlvv2` | contig/intlv → deinterleave | b8/b16/b32 |
| `vsqz` | contig+mask → compact | compress |
| `vusqz` | compact+mask → contig | expand |

---

## 10. Gather / scatter / index

| Op | Cat | Dtypes | In → Out |
|----|-----|--------|----------|
| `vci` | A | i32 | → index |
| `vgather` / `vgather2` | **C** | B32 | mem+index → contig |
| `vgatherb` | **C** | B8 | mem+index → contig |
| `vscatter` | **C** | b8/b16/b32 | contig+index → mem |

---

## 11. SFU / histogram

| Op | Cat | In dtype → Out | Layout |
|----|-----|----------------|--------|
| `vexpdif` | A | f16/f32 → f32 | same |
| `vaxpy` / `vlrelu` / `vprelu` | A | f16, f32 | same |
| `vmull` | B | i32×i32 → low/high i32 | contig |
| `vmula` | A | f16/bf16/f32 | same |
| `vmulscvt` | B | f32 → f16 | may PART |
| `vchist` / `vdhist` | B | ui8 → ui16 | contig (fixed shapes) |

---

## 12. Predicate

| Op | Out | Notes |
|----|-----|-------|
| `create_mask` | mask b8/b16/b32 | prefix / first-N |
| `create_group_mask` | mask | `{group=C}` |

---

## 13. Known gaps (explicit)

| Item | Status |
|------|--------|
| bf16 on `vc*` / `vcg*` | **gap** — illegal until proven |
| bf16 on unary abs/neg/exp… | **gap** |
| fp8/fp4 full vector MI matrix | **partial** (VMI L×T + cast evidence) |
| MRG\*CHN stores | surface retained, A5 validation unsupported |
| `vmuls`/`vmaxs`/`vmins` exact lists | inferred from `vadds` family |
| `Expand(masked_recompute)` | missing lowering |

---

## 14. Related

- Morph AcceptedLayouts: [`isa_op_catalog.yaml`](isa_op_catalog.yaml)
- Layout vocab: [`layout_types.md`](layout_types.md)
- Benchmark cover: [`benchmark_isa_coverage.md`](benchmark_isa_coverage.md)
