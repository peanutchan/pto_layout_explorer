# Morph algebra (Layer 1 — definition)

**Status:** foundation (definition-first)  
**Role:** Typed transforms between layouts; **validity only** (no cost).  
**Depends on:** [`layout_types.md`](layout_types.md)  
**Consumed by:** [`isa_op_catalog.md`](isa_op_catalog.md), later cost/solver layers.

---

## 1. Morph as a typed edge

```text
τ : L_src  →  L_dst
```

A transform sequence `τ₁; τ₂; …; τₙ` is **valid** iff for every intermediate
value `v` with layout `L_v` and every consumer op `op`:

```text
L_v ∈ AcceptedLayouts(op)
```

and each morph preserves element / group-axis semantics (isomorphism on the
logical tensor, modulo documented pad/garbage lanes and masks).

**Validity is independent of cost.** Illegal morphs are rejected before scoring.

---

## 2. Morph catalog

| Morph | Signature (sketch) | Meaning | Typical realization (see ISA catalog) |
|-------|--------------------|---------|----------------------------------------|
| `KeepLive` | `L → L` | Same VF, same VREG; no move | identity |
| `Compact(G)` | `expand/contig → compact(G)` | Pack G group results into slots | `vstore(..., group=G)` / reduce result type |
| `Expand(G,mode)` | `compact(G) → expand(G,mode)` | Ungroup / broadcast slots into VL | `vload` BRC/E2B, `vbrc`, `vselr`, masked recompute |
| `Deintlv(n)` | `intlv(n) → dintlv(n)` or `cont → dintlv` | Channel split | LSU `DINTLV_B*` or EXU `vdintlv` |
| `Intlv(n)` | `dintlv(n) → intlv(n)` | Channel merge | LSU `INTLV_B*` or EXU `vintlv` |
| `Pack(w)` | `cont → pack(w)` | Width morph narrow | `PK*` / `PK4_B32` on store |
| `Unpack(w)` | `pack(w) → cont/wide` | Width morph widen | `UNPK_B*` on load |
| `MaterializeBoundary` | `(L_prod, L_cons)` via mem | Store with `store_view`, load with `load_view` | UB ST + LD; views may differ |
| `StageSplit` | insert cut in VF graph | Then Materialize or KeepLive across cut | **compiler missing today** |
| `ToVLane(C)` | `cont → vlane(C)` | Assert/pack M-A mapping | tile load / `group_view` if 32B-legal |
| `FromVLane(C)` | `vlane(C) → cont/compact` | Drop VLane view | after `vcg*` → compact |
| `PartConvert(p)` | `parity/cont → part(p)` / reverse | R6 PART / radix map | `vcvt` PART + UNPK/PK4 |
| `Gather` | `mem + index → contig` | Indexed load | `vgather*` / `vselr` / materialize |
| `Scatter` | `contig + index → mem` | Indexed store | `vscatter` |
| `ToNZ` / `FromNZ` | `cont ↔ nz` | Affine ND↔NZ map | `vsstb` / block-stride / host |
| `VlPack(g)` | `cont → vl_pack(g)` | Pack g tokens into one VF | MoE schedule (not Compact↔Expand) |
| `HostTile` | host pre-layout → `mem` | Changed I/O contract control | P-BRC-03; never count as device morph win |

`mode` on Expand ∈ `{e2b, brc, vbrc, vselr, masked_recompute}`.

---

## 3. Validity rules

### 3.1 Consumer gate

```text
Valid(τ, op)  ⇔  apply(τ, L_src) ∈ AcceptedLayouts(op)
```

`AcceptedLayouts` is defined per op in [`isa_op_catalog.yaml`](isa_op_catalog.yaml).

### 3.2 Group / 32B gate

Any morph that targets `vlane(C)` or feeds `vcg*` must satisfy:

```text
C · sizeof(T) % 32 == 0
```

Otherwise the morph is **invalid** (must insert Materialize + realign, or reject).

### 3.3 Mutual exclusion on one LD/ST

On a single `vload`/`vstore`, at most one of:

- `{dist_mode=…}`
- `{group=C}` (+ stride)
- `%block_stride`

Combinations are **invalid** (ISA contract).

### 3.4 Stage cut

Producer and consumer layouts may disagree **only** at:

1. an EXU shuffle morph (`Deintlv`, `Expand(vselr|vbrc)`, …), or
2. a `MaterializeBoundary` (mem edge with independent store_view / load_view).

`StageSplit` constructs such a cut; without it, KeepLive requires `L_prod = L_cons`.

---

## 4. Identity / inverse lemmas (v1)

| Lemma | Statement | Conditions |
|-------|-----------|------------|
| Compact↔Expand | `Compact(G) ∘ Expand(G, e2b\|brc) = id` on group axis | pad slots masked / unused |
| Expand↔Compact | `Expand ∘ Compact = id` | garbage lanes masked |
| DINTLV↔INTLV | `Deintlv(2) ∘ Intlv(2) = id` | catalog widths B8/B16/B32 |
| UNPK↔PK | `Unpack(w) ∘ Pack(w) = id` | supported lane_stride / PK* |
| KeepLive | `KeepLive = id` | always |

Proof style: local constraint propagation + materialize escape hatch
(XLA LayoutAssignment-style). Not global schedule search.

---

## 5. Free-morph lemma (validity-adjacent policy)

If a value **already** touches UB (reload, cross-VF, spill), attaching an LSU
`dist_*` morph on that ST/LD does not add an **extra EXU shuffle**. Prefer LSU
dist morph over EXU rearrange when a memory touch is already required.

This is a **policy hint for Layer 2 cost**, not a validity axiom — both LSU and
EXU realizations may be valid; free-morph only affects ranking.

---

## 6. Worked validity examples

### 6.1 Quant reduce → apply (valid)

```text
vals : contiguous
  → vcmax {group=G}     requires vlane or contig with legal G → produces compact(G)
  → Expand(G, brc)      compact → expand via BRC_BLK load   [MaterializeBoundary]
  → vmul with vals      expand broadcast-compatible with contiguous
```

Valid iff `G` satisfies 32B rule when lowering reduce via `vcg*`.

### 6.2 Unaligned group reduce (invalid without morph)

```text
vals : contiguous, G with C·sizeof(T) % 32 ≠ 0
  → vcgmax                ILLEGAL (AcceptedLayouts = vlane_32B only)
```

Valid repair: Materialize / fold to 32B-aligned `vlane`, then `vcg*`, or use
Category-C fold (`vcmax` tree) if catalog allows.

### 6.3 Illegal LD attribute combo

```text
vload {dist_mode=brc, group=8}   ILLEGAL (mutual exclusion)
```

---

## 7. Morph → ISA realization cross-check

| Morph | ≥1 ISA row | Notes |
|-------|:----------:|-------|
| KeepLive | yes | identity |
| Compact(G) | yes | group store / reduce result |
| Expand(G,e2b/brc) | yes | `vlds` BRC_BLK / E2B |
| Expand(G,vbrc) | yes | EXU `vbrc` / `vdup` paths |
| Expand(G,vselr) | partial | ISA lists `vselr`; some stacks fail legalize |
| Expand(G,masked_recompute) | **missing** lowering | documented; not in compiler |
| Deintlv / Intlv | yes | LSU + EXU |
| Pack / Unpack | yes | PK* / UNPK* |
| MaterializeBoundary | yes | ST+LD pair |
| StageSplit | **missing** | spill RFC only |
| ToVLane(C) | yes | tile / group_view if 32B-ok |
| PartConvert | yes | `vcvt` PART + UNPK4/PK4 |
| Gather / Scatter | yes | `vgather*` / `vscatter` / `vselr` |
| ToNZ / FromNZ | yes | `vsstb` / block-stride |
| VlPack(g) | schedule | MoE packing; not a Compact↔Expand morph |
| HostTile | control-only | invalid as device morph claim |

---

## 8. Related

- Layout vocabulary: [`layout_types.md`](layout_types.md)
- Per-op accept/reject: [`isa_op_catalog.md`](isa_op_catalog.md)
- Layer 2 cost / Layer 3 solver: consume this algebra; do not redefine morphs
