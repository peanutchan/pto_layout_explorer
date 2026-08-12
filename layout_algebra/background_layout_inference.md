# Background: VMI Layout Inference — Problem, Expectation, and Layered Solution

**Status:** Draft background (feeds RFCs; not a replacement for them)  
**Soul companions:**
[`../rfc_vmi_layout_algebra.md`](../rfc_vmi_layout_algebra.md),
[`../rfc_vmi_spill_layout_reference.md`](../rfc_vmi_spill_layout_reference.md),
[`../vmi_topk_gate_register_pressure_aware_scheduling.md`](../vmi_topk_gate_register_pressure_aware_scheduling.md),
[`parallel-reduce-fill-to-vmi.md`](parallel-reduce-fill-to-vmi.md)  
**Evidence:** [`coverage_matrix.md`](coverage_matrix.md), [`benchmark_catalog.md`](benchmark_catalog.md),
[`algebra_ptoas_contract.md`](algebra_ptoas_contract.md), [`hw_exploration_b2.md`](hw_exploration_b2.md)

---

## 0. Soul question

**How do we let programmers write logical SIMD compute — either hand-written
VMI regs *or* `T.Parallel` / `T.reduce` / `T.fill` TIR lowered to SIMD —
while the compiler alone bridges the gap to hardware’s finite AcceptedLayouts
— without baking microarch choices (`dist_mode`, E2B vs `vbrc`, VF splits,
VRF vs UB spill, host pre-tiling) into every kernel?**

**Claim (same problem, two fronts):** Supporting **`T.Parallel`-style TIR →
SIMD** translation does **not** avoid layout inference. It **surfaces the same
decisions** already painful in hand-written VMI (Cases A–F): KeepLive vs
MaterializeBoundary, expand/`dist_mode` on ld/st, reducer residency under
VRF pressure, **and where in the loop nest the materialize sits** (A5
`mem_bar` after ST/LD kills pipelined LSU and opens compute bubbles — §2.8).
The only difference is *who emits the first VMI* — a human or the TIR→SIMD
lowering pass. Both need the same algebra / cost / plan stack.

This document answers that question in four moves:

1. **What is broken today** — concrete PTOAS / TileLang cases, issues, and
   benchmarks (who pays: author or customized pass).
2. **What we expect** — programming model, ownership, and success bar before
   naming any framework.
3. **What the new framework is** — Layout Algebra → Cost → Selection →
   `layout_plan` apply.
4. **How the framework achieves the expectation** — expectation → layer map,
   claims, and non-claims.

---

## 1. Problem statement (before the algebra story)

### 1.1 Logical intent vs physical layout

Programmers think in **logical** contiguous `vreg<L×T>` plus group / broadcast /
reduce semantics:

```text
x = vload(...)
amax = vcmax(abs(x), group=G)
y = vmul(x, broadcast(recip(amax), group=G))
vstore(quant(y), ...)
```

Hardware accepts only a **finite** set of layouts per op (contiguous, VLane-32B,
DINTLV/INTLV, BRC/E2B, pack/unpack, …). Bridging that gap today is mostly
**hand-written** in TileLang VMI sources or frozen into PTOAS lowering when the
user already emitted the right ops.

### 1.2 Two failure modes that look different but share one edge

| Trigger | Typical kernels | What user writes today |
|---------|-----------------|------------------------|
| **Layout-driven** | quant reduce→apply, cast_back scale expand | Extra `SimdVF`, `recip_ub` / `scale_*_ub`, `dist_mode="brc"`, explicit `vbrc` |
| **Pressure-driven** | `topk_gate` K-loop, fat live sets | In-reg vs UB-stream branches, remat `vci`/`vadds`, mem_bar |

Both need the same compiler object: a **MaterializeBoundary** (UB ST/LD with
chosen store_view / load_view). Naming (“layout copy” vs “reg spill layout”) is
secondary; **pass order** is not.

### 1.3 Why “PTOAS already has layout passes” is not enough

Today’s PTOAS-vmi pipeline:

```text
VMI IR
  → vmi-layout-assignment
  → vmi-layout-propagation (ensure_layout)
  → vmi-to-vpto → VPTO → LLVM
```

Optional newer contract ([`algebra_ptoas_contract.md`](algebra_ptoas_contract.md)):

```text
layout.algebra → pto.vmi.layout_plan → apply → assigned VMI → VPTO
```

**What works:** when the IR already contains the morph (`dist_mode`,
`group_broadcast_load`, explicit `vcg*` seeds), lowering is largely implemented.

**What does not:** auto **StageSplit**, compiler-owned **MaterializeBoundary**,
and **cost-aware choice** among Legal expand paths (`vselr` vs E2B vs `vbrc` vs
future `vgroup_bcast`). Those remain author policy or offline explorer ranking.

---

## 2. What is broken today — cases, issues, and who owns the workaround

### 2.1 Coverage snapshot (PTOAS-vmi)

From [`coverage_matrix.md`](coverage_matrix.md):

| Morph / decision | Status | Who owns it today |
|------------------|--------|-------------------|
| `vcg*` group reduce | implemented | Compiler (when group legal / seeded) |
| Grouped bcast `vselr` | implemented (default) | Compiler default; not cost-selected |
| Compact ST → Expand LD (E2B/BRC) | partial / **user-manual** | Author writes UB + `dist_mode` |
| DINTLV / INTLV / Pack | partial | Explicit op / layout seed |
| StageSplit | **missing** | Author: 2×`SimdVF` or host pre-split |
| MaterializeBoundary | **missing** | Author or explorer override plan |
| Masked-recompute bcast | **missing** | Doc only |
| KeepLive vs spill heuristic | **none** | Author / RA identity spill only |

**Bottom line:** PTOAS can *lower* layouts; it does not *infer stage boundaries*
or *select among Legal morphs under TargetCaps*.

---

### 2.2 Case book — how it looks in source

#### Case A — `per_token_cast` (Q-VMI-01): layout-driven stage split

**Desired logical IR (one VF):**

```text
with T.SimdVF():
    x = vload(x_ub, size=TILE)
    amax = vcmax(abs(x), group=8)
    recip = encode(amax)                 # compact V<8>
    y = vmul(x, broadcast(recip, group=8))
    vstore(quant(y), q_ub)
```

**What experts write today** (worktree
`examples/ascend/vmi/quant/per_token_cast_vmi.py`):

1. Allocate `recip_ub` with padded slots.
2. **VF1:** reduce + encode + `vstore(recip, recip_ub, group=8)` (compact).
3. **VF2:** `vload(recip_ub, size=TILE, dist_mode="brc", group=8)` then apply.

```text
# Phase 1 — compact store (user)
T.vmi.vstore(recip, recip_ub[i, tile * RECIP_SLOT], group=GROUPS_PER_STRIP)

# Phase 2 — expand reload (user microarch binding)
recip_v = T.vmi.vload(
    recip_ub[i, tile * RECIP_SLOT],
    size=TILE, dist_mode="brc", group=GROUPS_PER_STRIP,
)
```

| Concern | Manual today | Who pays |
|---------|--------------|----------|
| Split amax/encode from apply | 2×`SimdVF` | Author |
| Compact vs expand views | `group=` store + `dist_mode="brc"` | Author |
| Prefer LSU E2B over EXU `vbrc`/`vselr` | Hand-picked brc reload | Author (+ default `vselr` in other paths) |
| Pad slot size / stride | Hardcoded `RECIP_SLOT` | Author |

**Perf / cost evidence:**

- TileKernels link: [#85](https://github.com/deepseek-ai/tilelang-deepseek/issues/85)
  (PTOAS feature gaps ↔ TK VMI ASC gap).
- Cost model (B2): Q-VMI-01 **2-VF** path scores ~46 with `ub_brc`;
  `vgroup_bcast` Δ **+44** — split tax is real even when ASC-parity morphs exist
  ([`hw_exploration_b2.md`](hw_exploration_b2.md)).
- Exact CA explorer (Q-VMI-01 template): legacy `vselr` vs auto `E2B_B32` both
  correct; choice is not yet “always min-cost”
  ([`algebra_ptoas_contract.md`](algebra_ptoas_contract.md)).

**Contrast control:** CI `example_simdvf_per_token_cast_to_fp8.py` (Q-CI-PT-01)
keeps a **single VF** + in-reg `vdupv` — proving the good form exists when the
expert schedules keep-live. That form is not inferred for production VMI quant.

---

#### Case B — `per_block_cast` (Q-VMI-02): same morph, different schedule tax

**Pattern:** Intra-VF (or phase) cut: compact `group=4` recip store → `brc`
reload over 128-lane strip.

| Concern | Manual today | Who pays |
|---------|--------------|----------|
| Compact→expand for 4 block scales | `recip_ub` + brc load | Author |
| ASC keeps inv in-reg via `vdintlv` | VMI often memory-mediated | Author / missing cost choice |
| Pipeline / `block_k` / stages legality | Tuning + hope | Author **and** PTOAS feature gap **05** |

**Evidence:**

- [#85](https://github.com/deepseek-ai/tilelang-deepseek/issues/85):
  `per_block_cast` **0.630×** ASC @ 8192×2048 — primary ask PTOAS **05**
  (stages / `block_k`), also **01/02** scale-path BW.
- [#55](https://github.com/deepseek-ai/tilelang-deepseek/pull/55):
  per_block opt; bf16×bf16 matched CCE; bf16×fp32 still ~7% behind.
- B2: same-VF `ub_brc` already near-optimal on cost model; **HW uplift small** —
  here a bad auto-split would hurt, and PTOAS stage legality still gates ASC
  parity.

---

#### Case C — `cast_back` (Q-VMI-03): wrong expand realization

**Pattern:** Compact scales in UB → need full-VL broadcast for dequant apply.

| Path | Typical realization | Who chose it |
|------|---------------------|--------------|
| ASC twin | `vlds(..., E2B_B16)` | Hand-tuned CCE |
| VMI often | compact `vload(group=…)` + EXU `vbrc` | Author / default |

```text
# Avoid (extra RVECEX)
compact = vload(..., group=8)
scale   = vbrc(compact)

# Prefer (LSU morph on reload)
scale = vload(..., dist=E2B)
```

**Evidence:**

- [#42](https://github.com/deepseek-ai/tilelang-deepseek/pull/42): diagnose
  cast_back VMI gap vs CCE (`gap_cast_back.md`); VF-side gap not explained by GM.
- [#85](https://github.com/deepseek-ai/tilelang-deepseek/issues/85): cast_back
  **0.823×** ASC @ 8192×2048 — PTOAS **05** after stages=1.
- B2 **P0-SW:** compiler StageSplit + **E2B** promoted **above** new ISA for
  cast_back (ASC twin witness).

---

#### Case D — `topk_gate`: pressure-driven policy in user code

**Algorithm** is stable; **storage policy** is not:

1. **In-register:** keep score/index chunks live across `K` (mask winners to `-inf`).
2. **UB-stream:** each `K` rematerialize indices, reload scores from UB, write
   back + `mem_bar`.

That split is a **register-pressure** choice (`E`, `num_groups`/VL packing, `K`,
HIVM VREG/PREG allocation) — today the **author** picks a branch
([`../vmi_topk_gate_register_pressure_aware_scheduling.md`](../vmi_topk_gate_register_pressure_aware_scheduling.md)).

**Adjacent PTOAS customization still forced into kernels:**

| Issue | Symptom | Workaround in product code |
|-------|---------|----------------------------|
| `vci(dyn, group=2)` base drop | Lane-id instead of absolute index | `vci(0, group=2)+vadds(offset)` — see `examples/ascend/vmi/topk_gate/topk_gate_vmi_vci_g2_problem.py` |
| Predicate / preg spill | SoftPost / PLDI walls | Disable SoftPost; hand schedule |
| Size-1 winner park | Need `dist_mode="1pt"` | Explicit store mode ([PR #127](https://github.com/deepseek-ai/tilelang-deepseek/pull/127) track) |

These show how often “layout / pressure / ISA legality” customization leaks
into TileLang sources when the pass stack is incomplete. Not every leak is a
layout-algebra problem (see §3.4 non-goals).

---

#### Case E — Production corpus freeze (pto-vmi ~147 families)

From spill RFC corpus audit:

| Bucket | ~Share | Today |
|--------|--------|-------|
| Elementwise / light layout | ~56% | Little BoundaryLayout win |
| Compiler-owned intermediate layout would help | ~34% | **~16 host workarounds** + **~26 explicit `dist_mode`/`group`** |
| Gather / rich NZ / predicate-intlv | ~17% | Deferred |

Examples of author/host binding: host `np.tile` / pre-deintlv when DSL lacked
on-device morph; FA `vload(..., dist_mode="brc")` for row scales; group_count
`dist_mode="dintlv"` for hist indices.

**Portability failure:** every `dist_mode` / host pre-layout is a **microarch
binding**. UB BW, new intlv/pack ISA, or LSU↔EXU balance change → re-port.

---

#### Case F — `pre_apply_mix` / MHC reducer: keep-live vs spill (TIR path B)

From [`parallel-reduce-fill-to-vmi.md`](parallel-reduce-fill-to-vmi.md): same DSL

```python
mgl = T.alloc_reducer(mhc, T.float32, replication='all')
T.fill(mgl, 0)
for i0_h in T.Pipelined(h // h_blk, ...):
    for i_mhc, i1_h in T.Parallel(mhc, h_blk):
        mgl[i_mhc] += ogl[i1_h] * xl[i_mhc, i1_h]
```

expands to TIR as **implicit reduce** (`kParallel` + accumulative `BufferStore`),
not always `tl.tileop.reduce`. Lowering today already picks path B
(`alloc_var` + `vmula` loop + final `vcadd`), but **where `mgl` lives** and
**how ogl/xl are staged** remains author/schedule-bound.

| Axis | GPU hard part (Nightly cuda) | NPU / VMI hard part |
|------|------------------------------|---------------------|
| Reducer `mgl[i_mhc]` | Often fits MRF / fragment with warp map on `i_mhc`; writeback layout is relatively **deterministic** (fragment vs shared by reduction scope) | VRF scarce: large `mhc` → cannot KeepLive all `mgl[i]` without **split or UB spill** |
| Operands `ogl` / `xl` | Split into **4 MRF partitions**; avoid reloading via shared / L1; thread–warp split on `i_mhc` | Chunk `ogl`/`xl` from UB each iteration; less about 4-way MRF, more about **acc live vs spill** |
| Cross op handoff | Fragment reuse often “just works” if indices match | Reduce→apply: KeepLive `vreg` **or** UB + `dist_mode` (brc/E2B) — see §5 of parallel-reduce doc (bf16 UB mid vs fp32 reg mid) |

**Who pays today (VMI):** author encodes `mix_grad_acc` UB round-trips and chunk
loops; compiler does not decide “entire `mgl[:]` stays in VRF” vs “spill slice
`i_mhc` to UB with which store/load view.”

This is the same MaterializeBoundary / pressure decision as topk and quant
recip — but triggered by **reducer footprint along `i_mhc`**, not only by
compact→expand layout conflict.

---

### 2.3 Issue / PR map (layout-adjacent)

| Ref | Title / ask | Relevance to this doc |
|-----|-------------|------------------------|
| [#85](https://github.com/deepseek-ai/tilelang-deepseek/issues/85) | PTOAS feature requests for tilelang-vmi perf | Quant/MHC ASC gaps tied to PTOAS `01…07` |
| PTOAS PR #997 + `docs/feature-gaps/vmi/` | Feature cases 01–07 | Stages, 1PT store, pack fuse, scale BW |
| [#42](https://github.com/deepseek-ai/tilelang-deepseek/pull/42) | Diagnose cast_back gap | E2B vs `vbrc` class |
| [#55](https://github.com/deepseek-ai/tilelang-deepseek/pull/55) | Optimize per_block_cast | Schedule + morph residual |
| [#120](https://github.com/deepseek-ai/tilelang-deepseek/issues/120) | AscendC vs PTO per_token SIMTVF | Stack IR divergence (control: not all gaps are layout) |
| Topk RFCs / `*_vci_g2_problem.py` | Pressure + `vci group=2` | Shared materialize edge + stack bugs |
| Nightly TK PRs #79/#80 | e2e VMI ports | Consumers of #85 closes |

**Separation rule:** Layout-inference claims must name a
[`benchmark_catalog.md`](benchmark_catalog.md) ID and algebra rule (R0–R9).
Stack gaps (stages legality, FP8 pack IR, SoftPost) stay attributed to PTOAS
features — they motivate expectation boundaries, not algebra scope creep.

---

### 2.4 Manual expression vs PTOAS customization today

| Decision | Programmer must express **today** | PTOAS / TileLang pass customization **today** |
|----------|-----------------------------------|-----------------------------------------------|
| Logical compute + group axis | Yes (`vcmax(..., group=G)`) | Validate 32B VLane rule |
| Stage cut reduce→apply | Yes (2× VF / phase) | None (StageSplit missing) |
| Compact ST / expand LD | Yes (`recip_ub`, `dist_mode`) | Lowers if present |
| Expand realization (`vselr`/`vbrc`/E2B) | Often yes | Default `vselr`; no argmin |
| KeepLive vs reread | Implicit by structure | No policy |
| DINTLV/PK from consumer | Often explicit seed | Partial assignment |
| In-reg vs UB-stream (topk) | Yes (two kernels/branches) | SoftPost / RA identity |
| Reducer `mgl[i_mhc]` KeepLive vs UB (MHC) | Chunk loops + `mix_grad_acc` stores | Path B lowering; no VRF-budget policy |
| Host pre-tile / pre-deintlv | Yes (~16 fam) | N/A |
| Override / A/B morph | Explorer / plan file | `layout_plan` override mode |
| Pipeline stages / `block_k` | Tuning + hope | Feature gap **05** |
| `vci(group=2)` correctness | Workaround `vadds` | ISA/legalize bug |

### 2.5 GPU vs NPU: same DSL, different layout-inference bottleneck

[`parallel-reduce-fill-to-vmi.md`](parallel-reduce-fill-to-vmi.md) shows DSL →
TIR → VMI is closed for read/compute/write. Layout inference does **not**
re-solve “is this a reduce?” — TIR already tagged that. What remains open is
**storage and view choice** of intermediates:

```text
GPU bottleneck (MHC-class):
  Map i_mhc → threads/warps; pack ogl/xl into MRF partitions (often 4-way)
  so the reduction does not bounce operands through shared / L1 again.
  Reduce *result* placement (fragment vs shared) is comparatively
  deterministic once reduction scope is known — less “reuse inference”,
  more “partition + thread map”.

NPU / Ascend VMI bottleneck (same kernel):
  Keep as much of mgl[i_mhc] (and compact reduce partials) in VRF as fits;
  if not: MaterializeBoundary to UB, and on every ld/st choose dist_mode
  (NORM / BRC / E2B / group slot, …). Operand tiling is UB↔VRF streaming;
  the scarce resource is VRF live range, not MRF partition count.
```

So: **GPU layout inference is weak at “reuse reduce results” because result
writes are already constrained; its hard problem is operand residency /
partitioning. NPU layout inference’s hard problem is reducer/partial
KeepLive vs spill + dist_mode** — exactly MaterializeBoundary + cost.

### 2.6 Do we interface with lowered TIR?

**Yes — as the recognition front-end; layout algebra decides after.**

| Stage | Artifact | Layout-inference role |
|-------|----------|------------------------|
| DSL | `T.Parallel` / `T.reduce` / `T.fill` / `alloc_reducer` | Semantic intent only |
| **Lowered TIR** | `For(kParallel)`, `tl.tileop.reduce`, `tl.tileop.fill`, accumulative `BufferStore` | **Pattern detection:** path A vs B, which buffers are reducers / fragments / shared, which axes are vreg dims |
| VMI SSA | `vcmax`/`vmula`/`vbrc`/`vstore{group}` | **Morph + plan:** KeepLive vs MaterializeBoundary, expand mode, `layout_plan` |
| VPTO / CA | physical MI | Verify / calibrate cost |

Contract:

1. TileLang lowering (or a TIR analysis pass) must expose reducer / fragment /
   mid-buffer facts into VMI (or an annotated layout_plan seed) — otherwise
   algebra only sees flat loads/stores.
2. PTOAS `layout_plan` apply stays on **VMI** ([`algebra_ptoas_contract.md`](algebra_ptoas_contract.md));
   it does not re-parse `T.Parallel` macros.
3. Hand-written `T.vmi.*` kernels (today’s TK-vmi) skip TIR tileops but must
   still accept the same plan/MaterializeBoundary decisions — dual entry,
   one algebra.

### 2.7 Claim: `T.Parallel` TIR → SIMD faces the **same** layout issue

[`parallel-reduce-fill-to-vmi.md`](parallel-reduce-fill-to-vmi.md) shows that
mapping `T.Parallel` / `T.reduce` / `T.fill` to VMI is **semantically closed**
(read–compute–write). That is necessary but **not sufficient** for a
production SIMD lowering.

**What TIR→SIMD already answers (closed):**

- Which loops are vreg dims vs serial dims
- Path A (`vcmax{group}`) vs path B (`vmula` rolling acc)
- How to emit eltwise / reduce / fill opcodes

**What TIR→SIMD still must decide (open — same as hand VMI):**

| Decision after “correct VMI opcodes” | Example from TIR→SIMD |
|--------------------------------------|------------------------|
| Keep reduce/partial in VRF vs spill to UB | `amax` / `recip` / `mgl[i_mhc]` live across following `T.Parallel` |
| If spill: which `dist_mode` / group slot on ST and LD | compact store + BRC/E2B reload vs NORM + EXU `vbrc` |
| StageSplit across tileops in one `SimdVF` | reduce tileop then parallel body without author 2×VF |
| Pressure when reducer axis is large | `alloc_reducer(mhc, …)` with big `mhc` — partial spill |
| Broadcast realization for cross-op reuse | fragment KeepLive vs UB mid (bf16 vs fp32 paths today) |

**Claim in one sentence:**

> Enabling `T.Parallel`-like TIR compute translation to SIMD **forces us to
> solve the same layout-inference / MaterializeBoundary / cost-selection
> problem** already visible in hand-written VMI quant, MHC, and topk — because
> the lowering will otherwise hardcode VRF vs UB and `dist_mode` the way
> experts do today, just inside the compiler instead of in Python.

Therefore layout algebra is not an optional polish on hand VMI; it is a
**blocking dependency** of the TIR→SIMD product path. Shipping opcode mapping
without L1–L3 leaves every Nightly cuda-style kernel with frozen mid-buffer
policy the moment it is auto-lowered.

### 2.8 Critical HW fact: A5 `mem_bar` on materialize ST/LD

On Ascend A5 SIMD, a **memory barrier around `vst`/`vld` used for materialize
/ spill is not a cheap fence**. It typically:

- **drains / stops pipelined LD/ST** in the VF,
- **opens a compute bubble** until the barrier completes,
- therefore costs far more than “2× LSU ops” when placed on a **hot inner
  loop**.

So MaterializeBoundary is **not only** `{KeepLive | spill}` × `{dist_mode}`.
It must also describe:

1. **which logical/TIR axis is split** (for example `i_mhc`),
2. the split factor / resident tile,
3. which resulting scope is “borrowed” as the bounded
   **rematerialization domain**, and
4. where the ST/LD + `mem_bar` is placed.

“Borrowed rematerialization space” means that a schedule split turns an
otherwise-too-large live value into a bounded slice whose storage can be
reused. For example:

```text
i_mhc = i_mhc_outer * B + i_mhc_inner

resident domain:       mgl[i_mhc_inner], size B, kept in VRF
materialize boundary:  once per i_mhc_outer tile
UB view:               mgl_ub[i_mhc_outer, i_mhc_inner]
```

`B` determines the VRF footprint. `ceildiv(mhc, B)` determines how many
materialize boundaries execute. The affine UB slot map determines whether
storage can be reused or must remain live across later consumers.

```text
Bad (common naive spill):
  for outer:
    for inner:                 # huge trip count
      ... compute ...
      vst spill; mem_bar; vld  # barrier × inner → LSU drain + compute bubble every iter

Better (often required):
  for i_mhc_outer:
    # B-wide mgl slice borrows VRF as its resident/remat domain
    for reduction_inner:
      ... compute mgl[i_mhc_inner] without per-iter spill barrier ...
    vst mgl_tile; mem_bar       # once per split-axis tile
```

| Placement | Typical effect on A5 |
|-----------|----------------------|
| Inner-loop ST/LD + `mem_bar` | Barrier tax × `T_inner` — often dominates; kills LSU software pipeline |
| Hoist to outer / stage split of outer | Barrier tax × `T_outer` (linear in coarser trips); preserves inner pipeline |
| KeepLive (no materialize) | No barrier from this edge; may raise VRF pressure / force other spills |
| Extra VF / stage instead of inner spill | Pays `w_vf` / launch once; may beat inner membar × trip |

**Consequence for this track:**

1. **TIR/schedule analysis** proposes dependency-legal split candidates:
   `(axis, factor, materialize_scope, scratch_map)`. Layout algebra must not
   invent an illegal loop transform.
2. **Layout Algebra (L1)** carries that split witness on each Legal
   MaterializeBoundary candidate. The split axis and borrowed resident/remat
   domain are part of the candidate—not merely a generic `nest_level`.
3. **Cost (L2)** derives VRF footprint, UB footprint, ST/LD traffic, reuse, and
   barrier count from the witness. The barrier/bubble term is at least linear
   in the number of executed materialize boundaries (and ideally sensitive to
   whether an LSU pipeline was live). Today’s `w_ldst` + `w_vf` alone
   understate inner-loop materialize.
4. **Solver (L3)** jointly chooses
   **split axis × split factor × resident/remat domain × morph × dist mode**—
   “spill in place” vs “split `i_mhc` so a B-wide slice stays in VRF” vs
   “split/hoist another outer axis”—rather than fixing spill inside the
   innermost loop by default.

This is a second complexity axis on top of compact→expand / dist_mode; ignoring
it makes MaterializeBoundary look artificially cheap and reproduces expert
bugs (inner recip/score spill with barrier every iteration).

### 2.9 Open boundary: latency-hiding unroll vs logical VL > HW 256B

Not every long-latency problem is a layout problem. On A5 the vector pipe has
long-latency chains (reduce, convert, muladd). Experts often **unroll** or keep
several independent accumulators / tiles in flight — similar in *intent* to
VLIW software pipelining, even though the machine is **renaming + OoO**: HW
can overlap independent ops, but the IR must still **expose enough independent
work** (and enough VRF) for the OoO window to fill bubbles.

Two candidate representations collide here:

| Mechanism | What it does | Layout-related? |
|-----------|--------------|-----------------|
| **Logical VL > HW 256B** (`vreg<L×T>` with `K>1` physical regs) | One logical op fans out across `K` arch vregs; widens independent lane work inside one vectorized statement | **Yes (width / multi-reg layout)** — already in [`layout_types.md`](layout_types.md) as `K` |
| **Unroll / multi-instance SWP** of a serial or weakly parallel loop | Duplicates accumulators / tiles across iterations so long-latency ops from iter `t` overlap compute of `t+1..t+U` | **No (schedule occupancy)** — classic schedule primitive |

```text
# A. Layout-ish: widen logical VL (K-fanout)
#    one statement, K physical regs, more ILP inside the vector op
acc = vmula(acc, x[0:K*VL], w[0:K*VL])     # logical L = K·VL_HW

# B. Schedule: unroll for latency chain overlap
#    U independent live instances; OoO overlaps their long-latency ops
acc0 = ...; acc1 = ...; ...; acc{U-1} = ...
for t in range(0, N, U):
    acc0 = vmula(acc0, x[t],   ...)
    acc1 = vmula(acc1, x[t+1], ...)
    ...
```

**Why people want Layout Algebra to “just do B via A”:** both raise VRF
pressure, both interact with MaterializeBoundary / remat split (§2.8), and both
can be scored by the same capacity + bubble cost model. Encoding everything as
“bigger logical VL” looks attractive because VMI already has `K`.

**Why that is the wrong collapse:**

1. **Semantics differ.** `K`-fanout is still *one* logical vector op with a
   fixed lane map / AcceptedLayouts. Unroll creates *multiple* live SSA values
   with different iteration indices and different dependence distances.
2. **Legality differs.** Widening `L` is constrained by op AcceptedLayouts,
   group/32B rules, and memory views. Unroll is constrained by loop-carried
   dependences and whether the reduction/scan allows independent instances.
3. **Cost shape differs.** `K` scales MI fanout roughly as `K·isa_cost`. Unroll
   factor `U` scales live VRF as `U·footprint` and overlaps latency as a
   function of chain depth vs OoO window — not the same as layout morph cost.
4. **On renaming/OoO HW**, you do **not** need VLIW-style explicit issue slots;
   you need **enough independent renamed values**. That is still a *schedule*
   decision about multiplicity / initiation interval, not a layout morph.

**Recommended ownership (claim):**

```text
Layout Algebra (L1)
  owns: layouts, morphs, K as multi-reg realization of logical VL,
        split-axis remat witnesses, dist_mode / MaterializeBoundary views

Schedule occupancy primitive (separate, feeds same L2/L3)
  owns: unroll factor U, software-pipeline stages, multi-accumulator
        instances for long-latency chains

Shared cost/solver (L2/L3)
  sees both: VRF bytes(K, U, resident_domain), N_boundary(split),
             bubble vs exposed ILP — joint capacity check
```

So: **do not** make Layout Algebra implicitly mean “logical VL ≫ 256B ⇒
unroll.” Keep logical VL / `K` as the layout-facing width story; add (or reuse)
an explicit **schedule occupancy** knob for latency-hiding multiplicity. The
solver may choose `(K, U, split_B)` together under TargetCaps, but the IR
concepts stay distinct — otherwise every latency problem gets mis-modeled as a
layout morph and TIR→SIMD cannot tell “widen vector” from “overlap iterations.”

**v1 practical stance:** when lowering `T.Parallel` / reduce path B, prefer
natural `K` from tile size; latency unroll only when dependence analysis marks
the loop as occupancy-legal. Cost model must already account for `U` live
copies so MaterializeBoundary does not assume a single resident tile.

---

## 3. What we expect

This section states the **desired end state** before introducing the framework.
Expectations are what product and RFCs will hold the work accountable to; layers
in §4–§5 are how we intend to meet them.

### 3.1 Programming-model expectation

Two equivalent author surfaces; **one** layout contract:

| Surface | What author writes | Who emits first VMI |
|---------|--------------------|---------------------|
| **A. Hand VMI** | `T.vmi.*` inside `SimdVF` | Author |
| **B. TIR tileops** | `T.Parallel` / `T.reduce` / `T.fill` / `alloc_reducer` | TIR→SIMD lowering |

Both must land on logical SIMD SSA **without** author (or lowering) baking
`dist_mode` / recip UB / dual VF solely for layout or pressure. Surface B does
**not** get a free pass: §2.7 claim — same KeepLive / spill / dist decisions.

**Hand-VMI shape (surface A):**

```text
with T.SimdVF():                    # one logical region
    x = vload(x_ub, size=TILE)      # payload GM/UB traffic OK
    amax = vcmax(abs(x), group=G) # group axis = algorithm hint
    y = vmul(x, broadcast(recip(amax), group=G))
    vstore(quant(y), q_ub)
```

**TIR shape (surface B) — same expectation after lowering:**

```text
# Nightly-style; must lower to SIMD without hardcoded mid layout
T.reduce_absmax(x_reshaped, amax, dim=2)
for i, j in T.Parallel(...):
    out[i, j] = quant(x[i, j] * recip(amax[...]))
```

**Must not be required** for layout morph correctness (either surface):

| Remove from source | Why it is microarch binding today |
|--------------------|-----------------------------------|
| Intermediate `recip_ub` / `scale_*_ub` solely for expand | Layout temp, not algorithm |
| Explicit `dist_mode="brc"` / E2B / pack on those temps | LSU vs EXU choice |
| Manual 2×`SimdVF` solely to stage amax vs apply | StageSplit policy |
| Dual topk in-reg vs UB-stream kernels | Pressure policy |
| Host `np.tile` / pre-deintlv for v1 catalog patterns | On-device morph should exist |
| Manual `mix_grad_acc` spill policy for large `mhc` | VRF budget / MaterializeBoundary |

**Still allowed:**

- Semantic hints: `group=G`, masks, payload loads/stores, `alloc_reducer` / fragment scope.
- Explicit `dist_mode` / `layout_plan` override as an **escape hatch** (authoritative when present).
- Explorer override for CA A/B and HW proposal evaluation.
- **Residency override** via `layout_plan` (`KeepLive` /
  `MaterializeBoundary@scope` / `Split(axis,B)@scope`) — authoritative when
  present; PTOAS apply rewrites IR (see [`algebra_ptoas_contract.md`](algebra_ptoas_contract.md)
  and explorer residency panel).

### 3.2 Ownership expectation (who decides what)

| Decision | Expected owner |
|----------|----------------|
| Stage cut (reduce→apply, cross-phase) | Compiler StageSplit |
| Across cut: KeepLive vs materialize+reread | Compiler (layout- or pressure-triggered) |
| **Which axis/factor creates a bounded resident/remat domain** | TIR proposes Legal splits; solver selects (`i_mhc→io×ii`, etc.) — §2.8 |
| **At which loop nest the materialize ST/LD (+ `mem_bar`) sits** | Compiler (hoist / outer split vs inner spill) — §2.8 |
| Store view / load view on materialize | Compiler BoundaryLayout |
| Expand realization among Legal set | Compiler selection under TargetCaps |
| DINTLV/PK when consumer AcceptedLayouts demand it | Compiler infer from op constraints |
| In-reg vs partial UB spill (topk) | Pressure planner reusing same materialize edge |
| Reducer `mgl[i_mhc]` KeepLive vs slice spill (MHC) | Same edge + VRF budget under TargetCaps |
| `dist_mode` on reducer/partial ld/st | BoundaryLayout over Legal expand/slot views |
| Retarget when UB BW / ISA / RF / **membar tax** change | Change TargetCaps + catalog — **not** VF bodies |
| **Logical VL / `K` multi-reg width** | Layout Algebra (AcceptedLayouts + fanout) — §2.9 |
| **Unroll / multi-acc for long-latency overlap** | **Schedule occupancy primitive** (not L1 morph); scored jointly in L2/L3 — §2.9 |
| Pipeline stages / `block_k` / pack-fuse legality | **PTOAS feature track** (parallel; not layout alone) |
| ISA bugs (`vci group=2`) | **PTOAS correctness** (not layout) |
| GPU MRF 4-way / warp map on `i_mhc` | **CUDA backend** (different bottleneck; not Ascend L1–L4) |

Layout-driven and pressure-driven rereads share one IR edge
(`MaterializeBoundary`); only the `reason=` tag differs. Pass order: StageSplit
+ BoundaryLayout **before** RA for layout-driven cuts; RA may insert more edges
for pressure.

### 3.3 Outcome expectation (by case)

| Case | Expectation when layout track lands |
|------|-------------------------------------|
| Q-VMI-01 per_token | Source is one logical VF; compiler may KeepLive, intra-VF materialize, or split — chosen, not hand-written |
| Q-VMI-02 per_block | Compact→expand without author `recip_ub`; do **not** invent a worse VF split when same-VF wins |
| Q-VMI-03 cast_back | Prefer ASC-like **E2B** over EXU `vbrc` when Legal and cheaper (B2 P0-SW) |
| Q-CI-PT-01 control | Keep single-VF in-reg path; algebra must not force useless UB materialize |
| topk_gate | One algorithmic kernel; compiler picks partial spill / remat policy |
| MHC `pre_apply_mix` (TK-MHC) | Large `mhc`: compiler keeps `mgl` slice in VRF or spills with chosen dist; author does not hardcode mid UB policy |
| pto-vmi ~16 host + ~26 explicit-dist fam | Layout moves on-device for v1 pattern catalog (~6 groups) |
| #85 **05/06/07**, `vci group=2` | **Not** claimed fixed by layout alone |

### 3.4 Portability expectation

Same logical corpus retargets when:

- UB bandwidth / LSU throughput changes,
- new intlv / pack / E2B / group ISAs appear,
- LD/ST vs RVECEX dual-issue balance flips,
- VREG / PREG capacity changes,
- VF launch / barrier cost changes,

by updating **TargetCaps + AcceptedLayouts catalog**, without rewriting ops-nn /
ops-transformer / TileKernels VF bodies.

### 3.5 Non-goals (expectation boundaries)

| Non-goal (v1) | Why |
|---------------|-----|
| Full cycle-accurate dual-issue / bank-conflict ILP | Complexity; spill RFC v1 says no |
| Ansor-style continuous schedule search | Out of scope for layout track |
| Replacing all explicit `dist_mode` hints | Overrides stay authoritative |
| Absorbing every PTOAS ASC gap (#85 05/06/07) | Stack features; algebra must not claim them |
| Fixing ISA legalize bugs (`vci group=2`) | Correctness track |

**Not a non-goal:** ignoring membar placement. Even v1 heuristics must
**prefer outer hoist / KeepLive / VF stage over inner-loop ST+`mem_bar`** when
trip counts are large; L2 must expose a barrier term so L3 can score it.
Full joint ILP over all loop splits can wait for v2 solver — the **cost
axis** must exist from the start.

**Also not collapsed into layout:** latency-hiding unroll / multi-accumulator
occupancy (§2.9). Score it with the same VRF capacity model; do **not** pretend
it is “logical VL > 256B” inside Layout Algebra.

### 3.6 Success bar (what “done” means for expectations)

| Bar | Concrete signal |
|-----|-----------------|
| Author UX | Q-VMI-01..03 sources drop layout temps; topk drops dual storage branches |
| Validity | Illegal morphs rejected at compile time (32B rule, LD attr exclusion, …) |
| Choice quality | Locked benchmarks: selected path matches calibrated `argmin` / ASC twin where claimed |
| Measurement | `layout_plan` auto ≈ override champion on exact CA for locked IDs |
| Portfolio | Host-workaround families in v1 catalog move on-device |
| Honesty | ASC parity still blocked by open PTOAS features stays attributed there |

---

## 4. What the new framework is

The framework is a **layered** compiler contract. Layers must not be conflated:
validity is not cost; cost is not selection; selection is not apply.

### 4.1 Layer map

```text
Layer 0  Programmer IR     logical VMI regs + optional semantic hints (group)
Layer 1  Layout Algebra    types + morph validity + AcceptedLayouts(op)
Layer 2  Cost model        TargetCaps score on Legal paths only
Layer 3  Selection         discrete argmin → later CSP/ILP
Layer 4  PTOAS apply       layout_plan → assigned VMI → VPTO → CA
```

```mermaid
flowchart LR
  logical["Layer 0: logical VF"]
  algebra["Layer 1: Legal morphs"]
  cost["Layer 2: Cost / TargetCaps"]
  select["Layer 3: argmin / solver"]
  apply["Layer 4: layout_plan apply"]
  logical --> algebra --> cost --> select --> apply
```

Existing CA / opsim / B2 shortlist work is **Layer 2–3 calibration evidence**,
not the definition of the algebra ([`../rfc_vmi_layout_algebra.md`](../rfc_vmi_layout_algebra.md)).

### 4.2 Layer responsibilities (definition only)

#### Layer 1 — Layout Algebra (validity)

**Question answered:** “Is this layout transition **legal** for this op / dtype /
VL / group, and does it carry a dependency-legal
`split-axis → bounded resident/remat domain` witness?”

| Owns | Does **not** own |
|------|------------------|
| Layout vocabulary (`contiguous`, `compact(G)`, `expand(G,mode)`, `vlane`, …) | Numeric performance |
| Morph catalog (KeepLive, Compact/Expand, Deintlv, MaterializeBoundary, StageSplit, …) | Which Legal path is fastest |
| **Split/materialize witness**: axis, factor, resident domain, materialize scope, scratch map | Choosing the witness without cost |
| Logical VL / `K` as multi-reg realization of `vreg<L×T>` | Unroll factor / SWP stages for latency overlap (§2.9) |
| `AcceptedLayouts(op)` + 32B group rule | Full loop-transform legality (fusion, dependence) — TIR/schedule analysis owns that; algebra consumes Legal witnesses |
| Identity lemmas (Compact↔Expand, DINTLV↔INTLV, …) | Pipeline stage count / `block_k` as PTOAS features |

Artifacts: [`layout_types.md`](layout_types.md), [`morph_algebra.md`](morph_algebra.md),
[`isa_op_catalog.yaml`](isa_op_catalog.yaml), [`mi_op_constraints.yaml`](mi_op_constraints.yaml).

#### Layer 2 — Cost model (rank Legal only)

**Question answered:** “Among **already Legal** paths, which is cheaper under
TargetCaps — including A5 **membar / bubble** tax?”

```text
cost(path) ≈ Σ fanout(K)·isa_cost(op_i)
           + materialize_ldst + setup
           + w_live·overflow + w_vf·split_penalty
           + w_membar · bubble(path) · N_boundary(split)
           + w_ub · UB_bytes(split,scratch_map)
           + w_live · VRF_bytes(K, U, resident_domain)   # §2.9: K vs unroll U

N_boundary(split) = product(trips outside materialize_scope)
                  · ceildiv(extent(split_axis), split_factor)
```

| Owns | Does **not** own |
|------|------------------|
| Scoring `ub_brc` / `vbrc` / `vselr` / oracle `vgroup_bcast` | Inventing illegal morphs |
| Weights (`w_vf`, `w_slide`, `w_ldst`, **`w_membar`**, …) | Proving global kernel optimum |
| Barrier cost vs derived `N_boundary(axis,factor,scope)` | Exact cycle-accurate drain simulation (v1: calibrated coefficient) |
| VRF/UB footprint and scratch reuse from resident domain + affine slot map | Inventing dependency-legal loop splits |
| Joint capacity of **`K` (layout width)** and **`U` (schedule occupancy)** | Declaring unroll a layout morph |
| Calibration against anchors / opsim ordinal ranks | Replacing device msprof forever |

**v1 stance:** no full ILP—but **do** enumerate a small schedule-derived
catalog, for example:

```text
KeepLive
split(i_mhc, B) + resident(mgl[ii] in VRF) + materialize@i_mhc_outer
materialize@reduction_inner
stage/VF split
```

Score `N_boundary`, VRF bytes, UB bytes, and `dist_mode`. Heuristic: never
default to inner ST+`mem_bar` when a coarser Legal split exists and its
resident tile fits VRF. LSU-dist preference (“free morph”) still applies
**only when** the memory touch is already required at that chosen scope.

Artifacts: [`scripts/cost_model.py`](scripts/cost_model.py),
[`target_caps_a5.calibrated.yaml`](target_caps_a5.calibrated.yaml).

#### Layer 3 — Selection / solver

**Question answered:** “Pick `p* = argmin Cost(p)` over `Legal(b)` for this
boundary—jointly over **split axis/factor × resident/remat domain ×
morph/dist mode**.”

| Phase | Mechanism | When |
|-------|-----------|------|
| **v1** | Argmin over schedule-proposed split witnesses + hoist heuristics | Quant R3/R9, cast_back E2B, MHC/topk spill |
| **v2** | CSP/ILP: split-axis/factor + residency + morph + optional **`U` occupancy** | Multi-cut graphs; large `mhc` / K-loop / long-latency chains |
| **Never (this track)** | Ansor-style continuous schedule search; encoding unroll as “fake big VL” | Out of scope / §2.9 anti-pattern |

Selection **consumes** Layer 1∩2; it must not redefine validity. The solver’s
extra complexity vs “pick dist_mode only” is exactly §2.8: **outer split so
KeepLive fits inner** vs **spill in place**.

#### Layer 4 — PTOAS apply + measurement

**Question answered:** “Emit the chosen plan and verify.”

| Mode | Role |
|------|------|
| `legacy` | Historical pipeline (baseline) |
| `auto` | Infer `pto.vmi.layout_plan` from unified VMI |
| `override` | Author/explorer forces a plan file (escape hatch / CA A/B) |

Exact CA / opsim must eventually attribute cycles to **membar bubbles** vs
pure LSU/EXU so `w_membar` calibrates ([`algebra_ptoas_contract.md`](algebra_ptoas_contract.md)).

### 4.3 Shared IR edge (implementation center)

```text
MaterializeBoundary {
  value:              logical VMI reg crossing a stage cut
  reason:             StageSplit | LayoutConflict | Pressure

  # Legal split witness produced from TIR/schedule analysis
  split_axis:         i_mhc | reduction_k | ...
  split_factor:       B
  resident_domain:    tile(split_axis, B)       # bounded VRF live set
  materialize_scope:  loop(i_mhc_outer) | Stage | VF
  scratch_map:        affine(logical indices → UB slots)
  reuse_lifetime:     producer_scope → last_consumer_scope

  mem_layout:         ContiguousPad
  store_view:         CompactGroup{g} | Id
  load_view:          Expand{E2B|BRC|DINTLV|…} | Id
  trip_hint:          symbolic extents for N_boundary
}
```

Suggested pass order (spill RFC Option A first, Option C framing):

```text
1. TIR dependence/liveness analysis
2. Propose Legal split witnesses (axis, factor, resident domain, scratch map)
3. VMI build (logical regs, one VF) [or hand-VMI annotations]
4. BoundaryLayoutAssign + cost/selection over witnesses
5. MaterializeBoundary   # KeepLive vs UB + dist + chosen split/remat domain
6. VF lowering / barriers # emit mem_bar only at chosen materialize scope
7. RA / pressure spill    # must reuse/re-score witnesses, not default inner
```

### 4.4 Positioning vs industry cousins

| System | Similarity | Difference for Ascend VMI |
|--------|------------|---------------------------|
| XLA LayoutAssignment + copy insertion | Early layout-driven copies before RA | Need LSU dist-mode morphs + VF stage cuts |
| TVM ConvertLayout / InferCorrectLayout | Op AcceptedLayouts | VLane-32B + fused LD/ST dist catalog |
| Mosaic VectorLayout | Compiler-owned vector layout | Explicit LSU vs EXU cost + `w_vf` |
| CuTe Layout Algebra | Strong compose/divide theory | CuTe has little numeric cost; we need TargetCaps for E2B vs `vbrc` vs split |

We are **not** “CuTe for Ascend” as a product. We are **XLA-style layout
assignment** with an Ascend-specific morph algebra and a thin cost layer.

---

## 5. How the framework achieves the expectation

Map each §3 expectation to the layer that delivers it. This is the
accountability section: if a bar fails, we know which layer to fix.

### 5.1 Expectation → layer map

| Expectation (§3) | Primary layer(s) | How it is achieved |
|------------------|------------------|--------------------|
| One logical VF; no layout temps | **L1** morphs + **L3/L4** StageSplit & MaterializeBoundary | Compiler inserts compact ST / expand LD; source stays SSA |
| Semantic `group=` stays; `dist_mode` optional | **L0** + **L1** AcceptedLayouts | Group is algorithm; realization is selected morph |
| Legal morphs only | **L1** | Reject illegal 32B / LD attr combos before scoring |
| Prefer E2B over `vbrc` on cast_back | **L2** + **L3** over Legal(R3) | Rank under TargetCaps; apply via `layout_plan` |
| Avoid useless VF split / keep Q-CI-PT-01 KeepLive | **L2** `w_vf` + **L3** heuristic | Split only when KeepLive loses on cost or legality |
| **Avoid inner-loop ST+`mem_bar` bubbles** | TIR split witnesses + **L1** annotation + **L2** `N_boundary` + **L3** | Select axis/factor whose bounded tile fits VRF and materializes at coarser scope (§2.8) |
| Long-latency ILP without VLIW schedule | **`K` in L1** + **`U` schedule occupancy** + shared L2 capacity | Do not encode unroll as logical VL≫256B (§2.9) |
| topk one kernel / partial spill | Shared **MaterializeBoundary** + pressure planner | Same edge, `reason=Pressure`; nest_level scored |
| MHC `mgl[i_mhc]` VRF vs UB + dist | **L2** live/overflow + **L3/L4** MaterializeBoundary | TIR marks reducer; plan chooses residency + view + nest |
| Host workarounds → on-device | **L1** Legal catalog for v1 pattern groups | Infer DINTLV/BRC/… instead of host pre-layout |
| Retarget across chips | **L2** TargetCaps + **L1** catalog | Change tables, not VF bodies |
| Escape hatch / CA A/B | **L4** override mode | Explicit plan remains authoritative |
| TIR pattern → VMI plan | TileLang TIR analysis → seed / VMI attrs | Algebra does not re-parse DSL macros |
| TIR→SIMD without frozen mid policy | **L1–L4 on every auto-lowered boundary** | §2.7: same problem as hand VMI; blocking for Parallel product path |
| #85 stages/pack, `vci group=2` | **Outside** | Parallel PTOAS tracks; not claimed here |
| GPU MRF partition / warp `i_mhc` | **Outside** Ascend layers | CUDA lowering; dual of NPU VRF problem |

### 5.2 Problem class → layer claims

| Problem class | Example | Solved by | Expected outcome |
|---------------|---------|-----------|------------------|
| Illegal layout composition | `vcg*` on non-32B group; `dist_mode`+`group` combo | **L1** reject / repair morph | Compile-time validity |
| Author compact→E2B boilerplate | Q-VMI-01/02/03 `recip_ub`+`brc` | **L1** + **L3/L4** StageSplit/Materialize | One logical VF; compiler inserts edge |
| Wrong expand pipe (EXU vs LSU) | cast_back `vbrc` vs E2B | **L2+L3** over Legal(R3) | Prefer E2B when caps say so (B2 P0-SW) |
| Unnecessary VF split tax | per_token 2-VF when KeepLive fits | **L3** heuristic / **L2** `w_vf` | KeepLive or intra-VF materialize |
| **Inner materialize membar bubble** | spill ST/LD inside hot `for` + `mem_bar` | TIR Legal split witnesses + **L1** annotation + **L2** `N_boundary` + **L3** | Choose axis/factor + borrowed resident domain; avoid default inner spill |
| Split unavoidable, EXU expand expensive | produce→encode→apply live too fat | **L2** oracle + **L3** | May motivate **P0-HW** `vgroup_bcast` after Legal set defined |
| Pressure cliffs (topk) | in-reg vs UB-stream | Shared edge + pressure planner | One algorithmic kernel |
| Retarget across chips | new intlv ISA / UB BW | **TargetCaps + catalog** | Portability |
| Host workarounds (~16 fam) | pre-deintlv / `np.tile` | On-device **L1** Legal morphs | Layout back on device |
| PTOAS stages/`block_k` / pack fuse | #85 **05/06/07** | **Outside** | Parallel PTOAS feature track |
| ISA bugs (`vci group=2`) | g2 problem repro | **Outside** | PTOAS correctness fix |

### 5.3 Delivery milestones (expectation → done signal)

| Milestone | Expectation met | Layer proof |
|-----------|-----------------|-------------|
| M1 Definition | Illegal paths cannot be selected | L1 YAML + lit reject illegal morphs |
| M2 Soft ranking | Offline Legal catalogs ranked stably | L2 calibrated caps + wave L1/L2 ordinals |
| M3 Auto stage edge | Q-VMI-01..03 compile without user `recip_ub` | L3/L4 StageSplit + MaterializeBoundary |
| M3b Split-aware materialize | Hot loops avoid per-iter `mem_bar`; bounded tile fits VRF | TIR axis/factor witness + L1 annotation + L2 footprint/`N_boundary` + L3 |
| M4 Expand choice | cast_back auto picks E2B over `vbrc` when claimed | L2+L3+L4 exact CA / ASC twin |
| M5 Pressure reuse | topk single kernel path uses same edge | Pressure planner + MaterializeBoundary |
| M6 Portfolio | v1 host-workaround families on-device | Corpus diff vs pto-vmi baseline |
| M7 Hard calib | Device msprof confirms soft ranks where gated | L2 hard_msprof + L4 CA |

### 5.4 What “achieved” looks like in source (before / after)

**Before (author pays):**

```text
# VF1
vstore(recip, recip_ub, group=G)
# VF2
recip_v = vload(recip_ub, dist_mode="brc", group=G)
y = vmul(x, recip_v)
```

**After (compiler pays; L1 legalize → L2/L3 choose → L4 emit):**

```text
# User
amax = vcmax(abs(x), group=G)
y = vmul(x, broadcast(recip(amax), group=G))

# Compiler may emit (example Legal path)
MaterializeBoundary(
  store_view=Compact(G), load_view=Expand(G, e2b|brc), reason=StageSplit)
```

Author still may override with an explicit plan; default path should not require it.

---

## 6. Reading order / related artifacts

1. This background — **broken → expect → framework → how achieved**
2. [`parallel-reduce-fill-to-vmi.md`](parallel-reduce-fill-to-vmi.md) — DSL→TIR→VMI; reduce path A/B; reg mid vs UB mid
3. [`../rfc_vmi_spill_layout_reference.md`](../rfc_vmi_spill_layout_reference.md) — programming model + pass order
4. [`../rfc_vmi_layout_algebra.md`](../rfc_vmi_layout_algebra.md) — Layer 1–3 definition map
5. [`coverage_matrix.md`](coverage_matrix.md) — what PTOAS implements today
6. [`benchmark_catalog.md`](benchmark_catalog.md) — locked IDs for proof obligations
7. [`hw_exploration_b2.md`](hw_exploration_b2.md) — SW-before-HW shortlist under calibrated costs
8. [`algebra_ptoas_contract.md`](algebra_ptoas_contract.md) — `layout_plan` apply path

---

## 7. One-paragraph summary

Today’s VMI path already abstracts many CCE tokens, but **stage boundaries,
expand realizations, and pressure spills remain author- or override-driven** —
visible in quant `recip_ub`+`dist_mode`, cast_back `vbrc` vs ASC E2B, topk
in-reg/UB-stream branches, MHC reducer residency, and ~16 host workarounds.
**The same decisions block `T.Parallel` / `T.reduce` / `T.fill` TIR→SIMD:**
opcode mapping is closed; KeepLive vs UB + `dist_mode` is not — and on A5,
**where** the materialize ST/LD sits matters as much as **whether**: inner-loop
`mem_bar` drains pipelined LSU and opens compute bubbles, so algebra must
expose nest/hoist as Legal candidates and cost must charge (at least linear)
barrier×trip for the solver. Layout algebra is a blocking dependency of that
product path, not an optional hand-VMI polish.
We expect one logical SIMD SSA (hand or auto-lowered), compiler-owned
MaterializeBoundary, cost-selected Legal morphs, and retarget via TargetCaps —
without claiming PTOAS stack gaps as layout wins. Layout Algebra defines
**Legal** morphs; the cost model **ranks** them; a v1 selector + PTOAS
`layout_plan` **applies** StageSplit/MaterializeBoundary; that pipeline is how
the expectation is met, layer by layer, for **both** entry surfaces.
