# Layout types (Layer 1 — definition)

**Status:** foundation (definition-first)  
**Role:** Closed vocabulary of layouts the programmer and compiler reason about.  
**No costs here** — validity and AcceptedLayouts live in sibling docs.  
**Sources:** [pto-vmi-design-exploration.md](../../../../PTO-Gym/docs/pto-vmi-design-exploration.md) §1.3 / §1.3.1, [rfc_vmi_layout_algebra.md](../rfc_vmi_layout_algebra.md) §2, VMI-ISA load-store.

---

## 0. Physical constants (A5)

| Symbol | Meaning |
|--------|---------|
| VREG | 256 B architectural vector register |
| VLane | **32 B** sub-lane; 8 VLanes per vreg |
| `E_v` | lanes per VLane = `32 / sizeof(T)` (f32→8, f16/bf16→16, i8/fp8→32) |
| `VL_B32` / `VL_B16` / `VL_B8` | 64 / 128 / 256 logical lanes per vreg |
| `K` | `ceil(L · bitwidth(T) / 2048)` physical regs for logical `L×T` |

Programmer default storage is **1D** `vreg<L×T>`. 2D structure appears as a
**view** (group axis) consumed by group-aware ops — not as a separate register
file type in v1.

---

## 1. Hard group-size rule (32B VLane)

A group axis with column width `C` (elements of type `T`) is **legal for
VLane-native ops** (`vcg*`, clean `group_view`) iff:

```text
C · sizeof(T) % 32 == 0
```

Equivalently: `C` is a multiple of `E_v`. Then each group is a whole number of
32B VLanes and never starts/ends mid-VLane.

| Degenerate | Meaning |
|------------|---------|
| `C = E_v` | one VLane per group |
| `C = 8 · E_v` | one full vreg per group |

**Consequence:** `vcgadd` / `vcgmax` / `vcgmin` accept only this VLane-aligned
layout. Unaligned `G` → must **materialize** (or fold) into a 32B-aligned form
before `vcg*`. Dynamic / data-dependent masking remains **1D-only**.

---

## 2. Layout kinds (closed set)

Each SSA value / mem buffer carries a layout descriptor. Orthogonal attributes
(`T`, VL class, `K`, mask) travel with the edge but are not layouts themselves.

### 2.1 Register / logical layouts

| ID | Notation | Meaning | Typical producer |
|----|----------|---------|------------------|
| `contiguous` | `L_cont` | Lane `i` holds element `i`; NORM packing | default `vload`, eltwise |
| `interleave(n)` | `L_intlv(n)` | Channel / parity packing (n-way AoS) | `vintlv`, LSU `INTLV_B*` |
| `deinterleave(n)` | `L_dintlv(n)` | Split channels (SoA / even-odd) | `vdintlv`, LSU `DINTLV_B*` |
| `pack(w)` | `L_pack(w)` | Narrow packed footprint (width morph) | `PK*` store, lane_stride |
| `unpack(w)` | `L_unpk(w)` | Widened from packed source | `UNPK_*` load |
| `compact(G)` | `L_compact(G)` | `G` group scalars / slots in one footprint | `vcmax {group=G}`, slot load |
| `expand(G,mode)` | `L_expand(G,mode)` | Each of `G` slots broadcast across `L/G` lanes | grouped `vbrc`, `BRC_BLK` LD |
| `vlane(C)` | `L_vlane(C)` | M-A: row-into-VLane; **requires 32B rule** | tile load for `vcg*` |
| `part(p)` | `L_part(p)` | PART / radix lane map (`PART_EVEN/ODD`, Bin_N*) | R6 width convert |
| `parity` | `L_parity` | even/odd channel streams after DINTLV | MX / quant prep |
| `index` | `L_index` | integer offset vector for gather/scatter | `vci` / `vgather*` |
| `nz` / `fractal` | `L_nz` | ND→NZ / fractal GM tiling (consumer gemm) | FA / cast ND2NZ |
| `vl_pack(g)` | `L_vlpack(g)` | multi-token VL packing (g=1 VL64, g=2 VL128) | MoE topk_gate |
| `logical(N,T)` | `L_logical` | Programmer-facing `vreg<N×T>` (usually `contiguous`) | source IR |

`mode` on expand ∈ `{e2b, brc, vbrc, vselr, masked_recompute}` — realization
choice is a morph attribute; validity of the *layout* is “G slots expanded to VL”.

### 2.2 Memory layouts

| ID | Notation | Meaning |
|----|----------|---------|
| `mem.contiguous` | `L_mem(cont)` | UB buffer, stride-1 elements |
| `mem.pad` | `L_mem(pad)` | Contiguous + fixed pad slots (reduce identity) |
| `mem.stride` | `L_mem(stride)` | Row stride for `{group}` LD/ST |
| `mem.block_stride` | `L_mem(blk)` | 32B-block scattered access |
| `mem.nz` | `L_mem(nz)` | NZ / fractal physical order in UB/GM |

Memory layouts pair with **store_view / load_view** at a MaterializeBoundary
(see [`morph_algebra.md`](morph_algebra.md)).

### 2.3 Dist / access morph tags (on LD/ST edges)

These are not full value layouts; they annotate how mem ↔ reg is realized:

| Tag | ISA | Notes |
|-----|-----|-------|
| `dist.continuous` | `vlds/vsts NORM` | default |
| `dist.dintlv_Bn` | `DINTLV_B8/B16/B32` | n from element width |
| `dist.intlv_Bn` | `INTLV_B*` | store-side dual |
| `dist.unpk_Bn` | `UNPK_B*` | widening load |
| `dist.pk*` | `PK*` / `PK4_B32` | narrowing store |
| `dist.brc_Bn` | `BRC_B*` | scalar broadcast load |
| `dist.brc_blk` | `BRC_BLK` | block / group broadcast load |
| `dist.e2b` | E2B-class expand-on-load | compact ST → expand LD |
| `access.group` | `{group=C}` + stride | mutually exclusive with `dist_*` / block_stride |
| `access.block_stride` | `%block_stride` | mutually exclusive with `dist_*` / group |
| `access.vsstb` | `vsstb` (zero-repeat block store) | alias of block-stride store; FA NZ epilogue |
| `access.vldsx2` / `vstsx2` | paired DINTLV/INTLV transport | P-INT-04 |

---

## 3. Tile mappings (UB tile → nxVL)

From design-exploration M-A / M-B:

| Map | Name | When | Layout produced |
|-----|------|------|-----------------|
| **M-A** | row-into-VLane | `C ≤ E_v`, 32B-aligned | `vlane(C)` — `vcg*` native |
| **M-B** | interleaved cols | parity / DINTLV window | `deinterleave(2)` (+ parity attr) |

A single pure loop schedule implies **one uniform layout** across the tile.
Mixed layouts within one tile cannot share one schedule without a boundary.

---

## 4. Orthogonal attributes

| Attr | Role |
|------|------|
| dtype `T` | element type; drives `E_v`, `B*` suffix |
| VL class | `VL_B8` / `VL_B16` / `VL_B32` |
| `K` | physical-reg fan-out |
| mask / pred | 1D predicate; not a layout |
| pad / garbage policy | which lanes may hold reduce-identity |

---

## 5. Programmer starting point

```text
logical contiguous vreg<L×T>
        │
        ▼
  (optional) group_view / {group=C}   —— only if 32B rule holds for VLane ops
        │
        ▼
  compute ops under AcceptedLayouts(op)   —— see isa_op_catalog.md
        │
        ▼
  morph to target layout if consumer rejects current   —— see morph_algebra.md
```

The programmer starts from **logical contiguous** (or an explicit tile map).
The algebra decides whether a proposed target layout is reachable by a **valid**
morph sequence; cost/solver (Layer 2–3) only ranks among valid sequences.

---

## 6. Related

- Morphs + validity: [`morph_algebra.md`](morph_algebra.md)
- ISA AcceptedLayouts: [`isa_op_catalog.md`](isa_op_catalog.md) / [`isa_op_catalog.yaml`](isa_op_catalog.yaml)
- Cost / solver: later layers; consume YAML, do not redefine types
