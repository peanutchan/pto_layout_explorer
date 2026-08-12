# Layout algebra — verification plan & counts

**Status:** docs/theory/B2 partial done; **full CA verification open**  
**Companion plan:** `~/.cursor/plans/layout_algebra_theory_7da8f6fe.plan.md`

---

## 1. Plan status (high level)

```text
[done] Shared algebra frame (RFC)
[done] A1 coverage matrix
[done] A2 seed cost model + partial anchor calibration
[done] B1 theory HW shortlist
[done] B2 partial merge (anchor-calibrated; not full CA)
[open] A2 full CA: identical-contract path variants + msprof/CA
[open] Promote TargetCaps partial → calibrated
[open] Re-lock B2 numbers under calibrated caps
[open] Feed gaps + HW asks back into spill RFC
```

| Work item | Status | Verification load |
|-----------|--------|-------------------|
| Shared framing | done | 0 |
| A1 coverage audit | done | signed-off matrix (morph table) |
| B1 theory HW | done | seed rankings only |
| A2 partial calibrate | done | **5** residual checks OK |
| B2 partial shortlist | done | narrative gates |
| **A2 full CA** | **open** | counts below |
| B2 final (calibrated) | blocked on A2 full | re-score only |

---

## 2. How many verifications?

Three nested layers. Do **not** add them blindly — they nest.

### Layer L0 — Locked IDs (proof set)

Must each have a filled proof worksheet (validity + finite-catalog min-cost claim):

| Bucket | Count | Notes |
|--------|------:|-------|
| Q-CI producers | **18** | PT-01/02 + CAST×16 |
| Q-CI PT shape expand (optional but recommended) | **+3** | PT-01 at N∈{1024,2048,4096} beyond default 8192 |
| Q-VMI | **4** | stage-boundary core |
| TK-MHC/MoE/swiglu | **7** | TK-MHC-01..03, TK-MOE-01..03, TK-SWI-01 |
| PTO DSL locked | **28** | P-BRC×4, P-RED×3, P-QUANT×4, P-INT×4, P-PACK×4, P-GATH×3, P-NZ×3, P-ID×3 |
| **L0 total (core)** | **57** | without PT shape expand |
| **L0 + PT shapes** | **60** | recommended |

CI consumers (blockscaled/gemm/fp8 vecadd, ~17 entries) are **heatmap/regression**, not L0 min-cost proofs.

### Layer L1 — Rule × candidate matrices (min-cost claim)

Each row needs **all legal variants compiled + ranked** (identical I/O contract):

| Rule matrix | Benches | Variants / bench | Cells |
|-------------|--------:|------------------:|------:|
| R1 ScalarBcast | 3 | 2 | **6** |
| R2 GroupReduce | 3 | 4 | **12** |
| R3 GroupExpand | 5 | 4 | **20** |
| R3+R9 boundary | 4 | 3 | **12** |
| R4 DintlvIntlv | 5 | 2 | **10** |
| R5+R6 Width morph | 4 | 2 | **8** |
| **L1 subtotal (planned)** | | | **~68** |
| **L1 expanded + scored** | | | **70** (`l1_variants.jsonl`) |

Overlap: R3 and R3+R9 share Q-VMI benches; R1 expands across 4 benches → **70** scored cells.

### Layer L2 — Generated R3+R9 G-sweep (critical gap)

From catalog §5:

```text
{per_token, per_block, cast_back, BlkScaleMul, VFComputeScaleMXFP4}
× {KeepLive+vbrc, KeepLive+vselr, compact-ST+BRC/E2B-LD, split-VF}
× {G=2,4,8,16 where legal}
```

| Axes | Size |
|------|-----:|
| modes | 5 |
| paths | 4 |
| G | 4 |
| **raw cells** | **80** |
| expected illegal / N/A (estimate) | ~20–30 |
| **L2 runnable estimate** | **~50–60** |

L2 is the main missing work for proving R3/R9; L1 R3 rows are the locked subset of L2.

### Layer L3 — Heatmap expansion (not proof)

| Set | Count | Role |
|-----|------:|------|
| TileKernels-vmi full matrix | **405** | regression heatmap |
| of which VMI supported today | **~160** | can run VMI vs ASC |
| of which layout-algebra relevant (quant stage-boundary + MHC BRC + MoE packing) | **~120** | B1/B2 coverage projection |

L3 does **not** require path variants for every row — only ASC/VMI wall-time (already largely measured).

---

## 3. Recommended verification budget (what to actually do)

Prioritized so HW/compiler claims harden first:

| Priority | What | Verifications | Done? |
|---------:|------|--------------:|:-----:|
| **P0** | Soft residual anchors (partial calib) | **5** | yes |
| **P1** | L2 R3+R9 generated matrix (critical) | **68** legal | **68/68 offline_pass** (22 wave-1 + 46 wave-2); msprof pending |
| **P2** | L1 remaining rule matrices (R1/R2/R4/R5/R6) | **70** cells | **70/70 offline_pass** (`l1_fit` all OK) |
| **P3** | L0 proof worksheets for all **57** locked IDs | **57** forms | **38 offline_partial / 19 stub** (`proof_worksheets.md`) |
| **P4** | L3 heatmap refresh on supported rows | **~160** wall-time (mostly already on disk) | mostly |
| **P5** | Final B2 re-score + spill RFC feed | **1** doc pass | **done** (soft; spill RFC cross-linked) |

### Bottom-line numbers to remember

| Question | Answer |
|----------|--------|
| Locked IDs to prove | **57** (60 with PT shapes) |
| Path-variant cells for min-cost (L1+L2 unique) | **~70–90** |
| Of those, critical first wave (R3+R9 G-sweep) | **68/68 offline_pass** (22 wave-1 + 46 wave-2); msprof pending |
| Soft checks already green | **5 / 5** |
| Full TileKernels heatmap rows | **405** (expansion, not all proofs) |
| Remaining for calibrated B2 | soft-calibrated **done**; hard msprof open on NPU host |

---

## 4. Per-verification checklist (P1 first wave)

For each L2 cell `(mode, path, G)`:

1. [ ] Same I/O contract as baseline (no host pre-tile cheat unless path=`host_tile`)
2. [ ] Compiles under tip tilelang/ptoas
3. [ ] Correctness vs reference (or ASC twin)
4. [ ] msprof/CA: `elem/cyc` + LSU vs SLIDE counters
5. [ ] Recorded in `heatmaps/path_variants.jsonl`
6. [ ] Rank matches / residual explained vs `cost_model.py`

Machine-readable cell list: [`verification_matrix.json`](verification_matrix.json).

---

## 5. Continue path (next commits of work)

1. Emit L2 cell list + stub runner schema ← **done**
2. Generate kernel variants for Q-VMI-01/02/03 × paths × G ← **done**
3. Run wave-1 + wave-2 offline ← **done** (68/68)
4. Soft-calibrate TargetCaps ← **done**
5. Feed B2 into spill RFC ← **done**
6. Op-sim CA (msprof op simulator) ← **done** for critical 7 cells (`fit_opsim` OK; see `hard_calibration_blocked.md`)
7. L1 rule matrices (R1/R2/R4/R5/R6) ← **done** (70/70 offline)
8. L0 proof worksheets ← **done** (38 offline_partial from L1/L2; 19 stub)
9. Expand opsim to full wave-1/2 + fix vselr/SF compile gaps ← **open**
