# Output B Stage 1 — HW Exploration (Theory-First, Pre-CA)

**Status:** draft / pre-calibration  
**Depends on:** [`../rfc_vmi_layout_algebra.md`](../rfc_vmi_layout_algebra.md), [`target_caps_a5.md`](target_caps_a5.md)  
**Benchmark set:** [`benchmark_catalog.md`](benchmark_catalog.md)  
**Next:** Stage 2 merges Output A CA-calibrated TargetCaps and re-scores these tables.

This stage uses **seeded SPEC costs + existing benches** only. Numbers are for
**relative ranking**, not silicon claims.

---

## 1. Motivation (algebra)

From design-exploration Part 5 / spill RFC:

- **Group reduce** (`vcg*`) is cheap (1 op/reg, VLane-aligned).
- **Grouped broadcast** has **no native ISA** → today's choices:
  - UB roundtrip (`vsts` + `vlds BRC/E2B`) — RoT-1 default
  - `vselr` (~4× permute thruput hit + index reg)
  - `vbrc` / EXU slide (cast_back VMI path)
  - masked recompute (not lowered)

Compiler coverage ([`coverage_matrix.md`](coverage_matrix.md)): vselr + optional
UB BRC when user writes GBL; **no** auto StageSplit; **no** masked-recompute.

---

## 2. Candidate instructions

| Candidate | Semantics | Stub cost (seed) | Attacks |
|-----------|-----------|------------------|---------|
| **`vgroup_bcast {group=C}`** | Fan each VLane/group partial across its C lanes, reg-resident | `#mi=K`, ~7 cyc, dep=1 | Deletes UB BRC or `vselr`/`vbrc` on apply |
| **`vcgmax_bcast` / `vcgadd_bcast`** | Fused group reduce + immediate broadcast | `#mi=K`, ~7 cyc | Direct reduce→broadcast consumers only; **not** quant paths with reciprocal/encode between them |
| **Wider / multi-VLane group reduce** | Cross-VLane R-axis (SPEC O-2D.3) | TBD (fold + vcg or new op) | When G does not fit one VLane |
| **Group-aware EXU E2B** | Dual-issue friendly expand without UB | ~arith | If LSU special LD is saturated |

---

## 3. Benchmark basis (same set as Output A)

B1 no longer starts from four hand-picked examples. It evaluates candidates
against the locked quant + `pto-vmi/dsl` set in
[`benchmark_catalog.md`](benchmark_catalog.md).

### 3.1 Quant IDs

| ID | Role in B1 | Current path |
|----|------------|--------------|
| Q-CI-PT-01 | no-materialization control; scalar broadcast + PK4 (expand across group_block shapes) | KeepLive + `vdupv` |
| Q-CI-PT-02 | non-VMI/SimtVF control | fragment-local scale |
| Q-CI-CAST-* | width morph control (16 dtype pairs) | UNPK/PK/`PK4`/`UNPK4` + `vcvt` |
| Q-VMI-01 | per-token grouped reduce→expand→apply | split VF + compact ST/BRC LD, G=8 |
| Q-VMI-02 | per-block grouped reduce→expand→apply | same-VF compact ST/BRC LD, G=4 |
| Q-VMI-03 | cast-back group scale expand | compact LD + `vbrc`, G=8 |
| Q-VMI-04 | end-to-end quant/dequant guard | Q-VMI-01 + Q-VMI-03 |

### 3.1b MHC / MoE / swiglu IDs (TileKernels-vmi)

| ID | Role in B1 | Current path |
|----|------------|--------------|
| TK-MHC-01 | MHC post_fwd BRC on mix scalars | `vload(dist='brc')` KeepLive |
| TK-MHC-02 | MHC pre_apply_mix_fwd BRC | same |
| TK-MHC-03 | MHC multilayer stack guard | end-to-end (~0.3× ASC today) |
| TK-MOE-01/02 | topk_gate g=1 / g=2 packing | VL64 vs VL128 schedule |
| TK-MOE-03 | group_count histogram control | `vdhist` path |
| TK-SWI-01 | MoE swiglu_forward epilogue | KeepLive / width; no fused e4m3 yet |

### 3.2 PTO DSL IDs relevant to HW

| Candidate | Direct IDs | Control / negative IDs | Why |
|-----------|------------|------------------------|-----|
| H1 `vgroup_bcast` | P-BRC-02; generated consumers for P-RED-01/02 and P-QUANT-01/03 | P-BRC-01 (scalar `vdup`/BRC), P-ID-01..03 | distinguish grouped broadcast from cheap scalar broadcast |
| H2 fused `vcg*_bcast` | generated direct-apply consumer for P-RED-01B/02 | Q-VMI-01/02 (intervening reciprocal makes basic fusion invalid), P-RED-01 without consumer | fusion only has value when compact partials are immediately expanded |
| H3 multi-VLane group reduce | wider-C variants of P-RED-01/01B, P-QUANT-01/03 | direct VLane-aligned P-RED-01B | measure where fold/materialize starts winning |
| Group-aware EXU E2B | Q-VMI-03, P-BRC-02/04 | P-INT-01..04 (SLIDE/LSU pressure controls) | value depends on LSU vs EXQ0 contention |

All `pto-vmi/dsl` measurements use the 0804 147-family report. B1 records
coverage as **benchmark IDs affected / locked IDs**, not only peak predicted
speedup.

After the locked-set theory pass, B1 projects each candidate over the
TileKernels-vmi expansion matrix (**405** = quant + MHC + MoE): 130 per-token,
48 per-channel, 64 per-block, 8 cast-back, 24 round-trip, 32+32 swiglu,
16 post + 14 pre_apply_mix + 10 multilayer_recompute, 18 topk_gate, 6
group_count (plus lossless TODOs). Only supported/relevant rows contribute
to a candidate's value. This is the heatmap population for HW coverage.

---

## 4. Provisional value tables (seed scores)

Score units from [`target_caps_a5.md`](target_caps_a5.md).  
**Positive scoreΔ** = oracle cheaper than current.

### 4.1 Reduce→bcast leg only

| Case | Current | Current score | `vgroup_bcast` Δ | `vcg*_bcast` | Rank note |
|------|---------|--------------:|-----------------:|---------------:|-----------|
| per_token 2-VF | ub_brc | 46 | **+44** | **illegal** | Split tax dominates; native bcast can avoid materialization, but reduce+bcast fusion cannot cross reciprocal |
| per_token 1-VF | ub_brc | 2 | 0 | **illegal** | LSU morph already near-optimal |
| per_block | ub_brc | 1 | 0 | **illegal** | Reciprocal lies between reduce and expand |
| cast_back | vbrc | 8 | **+6** | **illegal** | No group reduce in cast-back |

### 4.2 Interpretation for ISA priority

1. **Highest provisional value:** remove **VF split + grouped bcast tax** on per-token-style pipelines → **`vgroup_bcast` + KeepLive** (no 2nd VF).
2. **cast_back:** native grouped bcast (or compiler E2B) beats hand `vbrc`; HW still helps if EXU SLIDE is contended.
3. **per_block / same-VF UB BRC:** HW uplift small on seed model — **compiler StageSplit/Materialize** may be enough; revisit after CA.
4. **P-BRC-02:** the real-shape kernel already uses one hoisted device
   `BRC_BLK` and is -26% vs CCE; this is positive evidence that LSU expansion
   can be near/better than the current baseline. P-BRC-03 is the separate
   host-pre-tile control.
5. **P-RED-01:** the measured +352% row uses masks + four `vcmax`, not direct
   `vcg*`. P-RED-01B is the separate direct-group compile/simulator witness;
   their results must not be mixed.

---

## 5. Best group-size exploration (theory)

**Constraint:** `C · sizeof(T) % 32 == 0`.

| dtype | E_v | Sweep C (elements) | Quant / MX anchor |
|-------|----:|--------------------|-------------------|
| f32 | 8 | 8, 16, 32, 64 | softmax row C=8 |
| bf16/f16 | 16 | 16, 32, 64, 128 | **C=32 → G_groups=8** on 256 |
| i8/fp8 | 32 | 32, 64, 128, 256 | MX block C=32 |

**G_groups sweep** (fixed MX-32): `L ∈ {64,128,256,512}` → `G = L/32 ∈ {2,4,8,16}`.

### Locked PTO DSL group anchors

| Benchmark ID | dtype / logical width | Current group structure | Sweep role |
|--------------|-----------------------|-------------------------|------------|
| P-BRC-02 | f16 / 128 | C=16 scales, BLK replicate ×8 | grouped-broadcast anchor |
| P-RED-01 | bf16 / 128 per row | four masked/full reductions | negative workaround anchor |
| P-RED-01B | bf16 / 128 per row | DINTLV + VMI `group=8` | direct-group anchor |
| P-QUANT-01 | f16 / 256 | DINTLV + grouped max/exp | group reduce under LSU morph |
| P-QUANT-03 | u8 / 256 | quant max / width conversion | group/pack interaction |
| P-RED-02 | f32 / 64 | full-row scalar reduce | negative control: H1 must not replace cheap scalar `vdup` |

For B1, each proposed group size must be instantiated on all compatible
anchors above; results from only Q-VMI-01 are insufficient.

### Provisional best-G under **current ISA**

| Mode | Best G (theory) | Why |
|------|-----------------|-----|
| per_token | **G=8** (C=32) | Matches MX; `vcg*` VLane-friendly; existing kernels |
| per_block | **G=4** on 128 strip | Matches block strip; ASC in-reg twin |
| cast_back | **G=8** | Scale tile = half VL packing |
| topk | **g=2** over g=1 | Measured +25% elem/cyc, +EXIPC |

### Provisional best-G if **`vgroup_bcast` free (~7 cyc)**

| Mode | Shift? | Note |
|------|--------|------|
| per_token | Still **G=8** primary; try G=16 on 512 tiles | Larger G reduces #partials but may hurt VLane packing |
| per_block | G=4 still; G=8 if strip widens | HW removes bcast asymmetry → can fuse apply |
| Softmax-like | Prefer **C=E_v** (one VLane) | Maximize `vcg*` util when bcast is free |

**Heatmap axes to fill in B2 / A2:**  
`quant_mode × G × {ub_brc, vbrc, vselr, oracle_*} × K` with measured elem/cyc.

---

## 6. Existing evidence heatmaps (list)

| Artifact | What it shows | Path |
|----------|---------------|------|
| Locked benchmark→rule catalog | exact quant + DSL evidence set | [`benchmark_catalog.md`](benchmark_catalog.md) |
| Topk g1/g2 msprof | group packing vs VF count | `examples/ascend/vmi/topk_gate/msprof_res/` |
| Quant bench_results | VMI/ASC ratios | quant worktree `bench_results.md` |
| pto-vmi 0804 table | IPC/EPC layout-sensitive gaps | `pto-vmi/docs/performance_analysis_0804.md` |
| Seed score ranking | theory path order | [`target_caps_a5.md`](target_caps_a5.md) |
| Coverage matrix | which morphs exist | [`coverage_matrix.md`](coverage_matrix.md) |

Literal 2D heatmap PNGs not generated in B1 — tables above are the theory heatmaps; A2 CA regression + scripts produce measured grids.

---

## 7. Draft ISA shortlist (B1)

| Priority | Candidate | Confidence (pre-CA) | Depends on compiler? |
|----------|-----------|---------------------|----------------------|
| **P0** | `vgroup_bcast` | **High** on split-heavy quant; **Medium** if KeepLive+E2B lands | StageSplit may shrink HW value on per-token |
| **P1-research** | fused `vcg*_bcast` | Low on current locked set; needs direct reduce→broadcast consumers | Basic form is invalid across quant reciprocal/encode |
| **P1** | Compiler E2B on cast_back (not new HW) | High — ASC already | Coverage gap, not ISA |
| **P2** | Multi-VLane group reduce | Medium — SPEC O-2D.3 | Need more corpus hits |
| **P3** | Masked-recompute as lowering (SW) | Low HW need | Missing morph in coverage |

**Architecture ask (draft):** one reg-resident grouped broadcast (or fused reduce+bcast) at ~PIPE_V cost, VLane-aligned `C`, predicate-aware — closes the Part 5 asymmetry that forces UB or `vselr`.

### Benchmark gates before promotion

| Candidate | B1 gate |
|-----------|---------|
| H1 `vgroup_bcast` | wins seeded cost on Q-VMI-01/02/03 and P-BRC-02; does not regress Q-CI-PT-01/P-BRC-01 controls |
| H2 fused `vcg*_bcast` | repeated reduce→expand consumer exists in Q-VMI-01/02 and generated P-RED apply variant; fusion preserves intervening reciprocal/encode semantics (otherwise H2 is invalid) |
| H3 multi-VLane reduce | ≥2 locked production patterns require C beyond direct VLane mapping and beat fold/materialize |

Important: quant reciprocal/encode sits between reduce and broadcast in some
kernels. A literal `reduce+broadcast` fusion is only valid if the instruction
can apply the intervening transform or if the proposal is instead
`group_bcast` after that transform. B1 must not count an invalid fusion as an
oracle win.

---

## 8. Stage 2 merge checklist (after Output A CA)

When `target_caps_a5` flips to `calibration: calibrated` (today: **partial** via
[`target_caps_a5.partial.yaml`](target_caps_a5.partial.yaml) → see
[`hw_exploration_b2.md`](hw_exploration_b2.md)):

- [x] Re-run score tables with partial caps / residual checks  
- [x] Diff B1 vs B2: cast_back → P0-SW E2B; H1 retained for split-heavy; MHC excluded  
- [ ] Recompute best-G with measured path-variant elem/cyc heatmaps (needs full A2)  
- [x] Fold coverage gaps (StageSplit present?) into “HW vs compiler” recommendation  
- [x] Report affected benchmark/family coverage, not only score delta  
- [x] Publish refined shortlist (`hw_exploration_b2.md`); keep this B1 doc as appendix  
- [ ] Promote partial → `calibration: calibrated` after identical-contract CA 

---

## 9. References

- Spill RFC free-morph + TargetCaps  
- PTO-Gym design-exploration §5.1–5.6, §6.1 RoT-1  
- performance_analysis_0804 (BlkScaleMul, AmaxPerBlock, BrcAdd)  
- topk msprof camodel_t4_e384_k9_resim_20260806  
