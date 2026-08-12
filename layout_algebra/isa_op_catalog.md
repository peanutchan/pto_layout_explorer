# ISA op catalog (Layer 1 — definition)

**Status:** foundation (definition-first)  
**Role:** Logical VMI op → AcceptedLayouts → HW ISA realization → illegal cases.  
**Machine-readable twin:** [`isa_op_catalog.yaml`](isa_op_catalog.yaml)  
**Full MI × dtype × layout:** [`mi_op_constraints.md`](mi_op_constraints.md) / [`mi_op_constraints.yaml`](mi_op_constraints.yaml)  
**Depends on:** [`layout_types.md`](layout_types.md), [`morph_algebra.md`](morph_algebra.md)  
**Sources:** VMI-ISA `01-load-store`, `04-broadcast`, `05-reduce`, `09-data-rearrange`; SPEC Groups 1/4/5/6/7; micro-ISA chapters for dtype matrices.

This file is the **morph-facing** AcceptedLayouts subset (what the algebra needs to
prove KeepLive / Compact / Expand / …). For **every MI op with dtype and I/O
layout constraints**, use [`mi_op_constraints.md`](mi_op_constraints.md).

Cost and utilization are **out of scope** here. Layer 2 scores only ops/paths this
catalog marks legal.

---

## 0. Conventions

| Field | Meaning |
|-------|---------|
| `accepts` | layouts legal on inputs (and produced outputs where noted) |
| `lowers_to` | `pto.mi` / A5 instruction class |
| `illegal` | combinations that must be rejected or remorphed |
| `group_rule` | extra predicate (esp. 32B VLane) |

**Mutual exclusion (all LD/ST):** `{dist_mode}` ⊥ `{group}` ⊥ `%block_stride`.

**32B rule:** `C · sizeof(T) % 32 == 0` for `vlane(C)` / `vcg*`.

---

## 1. Fused load / store (dist, group, block)

### 1.1 Continuous (NORM)

| Logical | Accepts | Produces | Lowers to | Illegal |
|---------|---------|----------|-----------|---------|
| `vload` default | `mem.contiguous` / pad | `contiguous` | `K × vlds NORM` | — |
| `vstore` default | `contiguous` (+ mask) | `mem.contiguous` | `K × vsts NORM` | — |

### 1.2 Deinterleave / Interleave (LSU)

| Logical | Accepts | Produces | Lowers to | Illegal |
|---------|---------|----------|-----------|---------|
| `vload` + DINTLV | `mem.*` interleaved stream | `deinterleave(2)` | `vlds DINTLV_B*` | + group or block_stride |
| `vstore` + INTLV | `deinterleave` / paired | `mem` interleaved | `vsts INTLV_B*` | + group or block_stride |

`B*` from element width: B32 / B16 / B8.

### 1.3 Unpack / Pack (width morph on LD/ST)

| Logical | Accepts | Produces | Lowers to | Illegal |
|---------|---------|----------|-----------|---------|
| `vload {dist_mode=unpack}` | narrow `mem` | widened `contiguous` / `unpack(w)` | `vlds UNPK_B*` | + group / block_stride |
| `vstore` packed quant | wide / pack view | narrow `mem` | `vsts PK*` / `PK4_B32` | wrong width / mask packing |

### 1.4 Broadcast loads (BRC / BRC_BLK)

| Logical | Accepts | Produces | Lowers to | Illegal |
|---------|---------|----------|-----------|---------|
| `vload {dist_mode=brc}` scalar | `mem` scalar slot | `expand(1,…)` / bcast axis | `vlds BRC_B*` | + group / block_stride |
| compact → expand reload | `mem` holding `compact(G)` | `expand(G,brc)` | `vlds BRC_BLK` (or E2B-class) | unaligned G for intended group map |

### 1.5 Group stride LD/ST

| Logical | Accepts | Produces | Lowers to | Notes |
|---------|---------|----------|-----------|-------|
| `vload {group=C}` slot (`L==C`) | `mem.stride` compact slots | `compact(C)` | per-slot scalar loads | `C ∈ {1,2,4,8}` typical |
| `vload {group=C}` full (`L>C`) | `mem.stride` rows | `contiguous` or tile | row-strided `vlds` | needs stride operand |
| `vstore {group=C}` | `compact(C)` or grouped | `mem.stride` | group store | dual of slot load |

**Illegal:** combine with `dist_mode` or `block_stride`.

### 1.6 Block-stride LD/ST

| Logical | Accepts | Produces | Lowers to | Illegal |
|---------|---------|----------|-----------|---------|
| `vload` + `%block_stride` | `mem.block_stride` | `contiguous` (scattered fill) | block-strided `vlds` | + dist_mode / group |
| `vstore` + `%block_stride` | `contiguous` + mask | `mem.block_stride` | block-strided `vsts` | + dist_mode / group |

Access unit is **32B blocks**.

### 1.7 E2B / MaterializeBoundary pair

Not a single opcode — a **morph pair**:

```text
vstore compact(G)  +  vload expand(G, e2b|brc)
```

Legal when store_view writes `compact(G)` and load_view reads expand-compatible
`mem`. See morph `MaterializeBoundary` + `Expand(G,e2b|brc)`.

---

## 2. Elementwise compute

| Logical | Accepts | Lowers to | Illegal |
|---------|---------|-----------|---------|
| `vadd`/`vmul`/… | both sides **same** layout, or one side broadcast-compatible expand/scalar | `K ×` pipe-V eltwise | mismatched packing without unify morph |

Unify morph (Deintlv, Expand, Materialize) must run **before** eltwise if layouts differ.

---

## 3. Reduce

### 3.1 Full / grouped `vcadd` / `vcmax` / `vcmin`

| Form | Accepts | Produces | Lowers to |
|------|---------|----------|-----------|
| no `group` | `contiguous` (+ mask) | `compact(1)` scalar | `vcadd`/`vcmax`/`vcmin` (+ K-fold if needed) |
| `{group=G}` VLane-aligned | `vlane` / contig with 32B-legal G | `compact(G)` | prefer `vcg*` when W=32B |
| `{group=G}` unaligned | contig | — | **not** direct `vcg*`; fold / materialize |

### 3.2 VLane group reduce — `vcgadd` / `vcgmax` / `vcgmin`

| Field | Value |
|-------|-------|
| **Accepts** | `vlane_32B` only (group width = whole VLane(s)) |
| **group_rule** | `C · sizeof(T) % 32 == 0` |
| **Produces** | `compact(G)` — one partial per VLane (or per group of VLanes) |
| **Lowers to** | `K × vcgadd` / `vcgmax` / `vcgmin` |
| **Illegal** | mid-VLane group start/end; unaligned `G`; treating as ordinary contig reduce |

Example (ISA): VL256×f16, `{group=8}` → 8 groups × 32 lanes = 8×32B VLanes → `vcg*`.

---

## 4. Broadcast

| Form | Accepts | Produces | Lowers to | Illegal / notes |
|------|---------|----------|-----------|-----------------|
| ungrouped `vbrc` / scalar | scalar or `compact(1)` | full-VL bcast | **`vdup`** (prefer) or UB `BRC_B*` | — |
| grouped `vbrc {group=G}` | `compact(G)` | `expand(G,…)` | **no single MI op** — catalog choices: UB `BRC_BLK`, `vselr`, masked recompute | fused `vcg*_bcast` across intervening reciprocal/encode **illegal** on quant graphs |

---

## 5. Data rearrange (in-reg)

| Logical | Accepts | Produces | Lowers to |
|---------|---------|----------|-----------|
| `vintlv` | two `contiguous` (same L,T) | `interleave(2)` halves | `K × vintlv` |
| `vdintlv` | paired / intlv | `deinterleave(2)` | `K × vdintlv` |
| `vselr` | vector + index | permuted / gather bcast | `vselr` (layout-sensitive; some stacks fail legalize) |
| `vsel` | mask + two vectors | masked select (same layout) | P-RED-01 |
| `vpack` / related | contig | pack view | EXU pack (when not on ST) |
| `vdupv` | scalar / lane0 | same as `vdup` family | Q-CI-PT-01 |

---

## 6. Convert / PART / width

| Logical | Accepts | Notes |
|---------|---------|-------|
| `vcvt` same layout | contig / matching pack | PART / parity maps on width change |
| PART convert | `parity` / `part(p)` | R6; Bin_N* / PART_EVEN/ODD |
| `UNPK4` / `PK4` | pack/unpack radix-4 | R6 / P-PACK-02/03 |
| PackHigher / PackLower | half-pack lanes | P-PACK-02/03 |
| narrow-on-store | pack view | prefer `PK*` on `vstore` over in-reg pack when mem edge exists |

---

## 7. Gather / scatter / index (R7)

| Logical | Accepts | Notes |
|---------|---------|-------|
| `vgather` / `vgather2` | `mem` + `index` → contig | indexed load |
| `vgatherb` | block/index variant | P-GATH-* |
| `vscatter` | contig + `index` → `mem` | indexed store |
| `vci` | builds `index` | index init |

---

## 8. NZ / fractal store (R8)

| Logical | Accepts | Notes |
|---------|---------|-------|
| `vsstb` | contig → `mem.nz` / block | zero-repeat block store; FA NZ epilogue |
| `%block_stride` store | contig → `mem.block_stride` | same family as `vsstb` |
| consumer fractal load | `L_nz` | blockscaled gemm consumers (Q-CI-BS-*) |

---

## 9. Histogram / MoE extras

| Logical | Accepts | Notes |
|---------|---------|-------|
| `vdhist` | contig / hist bins | TK-MOE-03 |
| VlPack schedule | `vl_pack(g)` | TK-MOE-01/02 (g=1/2); not an LD attribute |

---

## 10. Proposed HW (not current ISA; B2 shortlist)

| Name | Status | Notes |
|------|--------|-------|
| `vgroup_bcast` | proposed | Expand without MaterializeBoundary |
| `vcg*_bcast` | proposed / often illegal | fused group-reduce+bcast; **illegal** on quant reciprocal path |

---

## 11. Morph coverage vs this catalog

| Morph | Catalog coverage |
|-------|------------------|
| KeepLive | implicit |
| Compact / Expand (e2b,brc,vbrc) | §§1.5–1.7, 4 |
| Expand(vselr) | §5; legalize gaps noted |
| Expand(masked_recompute) | listed; **no lowering** in PTOAS-vmi today |
| Deintlv / Intlv | §§1.2, 5 |
| Pack / Unpack / UNPK4 / PK4 | §§1.3, 6 |
| MaterializeBoundary | §1.7 |
| StageSplit | **missing** in compiler |
| ToVLane / vcg* | §§3.2 |
| PartConvert | §6 |
| Gather / Scatter | §7 |
| ToNZ / FromNZ / vsstb | §8 |
| VlPack(g) | §9 |
| HostTile | control-only (catalog notes) |

---

## 12. Related

- Types: [`layout_types.md`](layout_types.md)
- Morph validity: [`morph_algebra.md`](morph_algebra.md)
- YAML for solvers: [`isa_op_catalog.yaml`](isa_op_catalog.yaml)
- Benchmark coverage verify: [`benchmark_isa_coverage.md`](benchmark_isa_coverage.md)
