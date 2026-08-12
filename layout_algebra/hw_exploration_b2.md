# Output B Stage 2 — HW Exploration (Partial-Calibration Merge)

**Status:** draft / **soft-calibrated** (`target_caps_a5.calibrated.yaml`; hard msprof open)  
**Inputs:** [`hw_exploration_b1.md`](hw_exploration_b1.md), [`target_caps_a5.calibrated.yaml`](target_caps_a5.calibrated.yaml), [`heatmaps/measured_anchors.json`](heatmaps/measured_anchors.json), [`heatmaps/calibration_report.json`](heatmaps/calibration_report.json)  
**Benchmark set:** [`benchmark_catalog.md`](benchmark_catalog.md) (Q-CI + Q-VMI + TK-MHC/MoE/swiglu + P-*)

This stage re-scores B1 under soft-calibrated TargetCaps (anchors + L2/L1
offline ordinal ranks). Hard `calibration_level: hard_msprof` still needs
device CA/msprof on an Ascend host.

```bash
python3 scripts/cost_model.py --calibrate \
  --write-caps target_caps_a5.partial.yaml \
  --write-residuals heatmaps/partial_ranking.json
```

---

## 1. What changed vs B1

| Item | B1 (seed) | B2 (partial) | Effect on HW ask |
|------|-----------|--------------|------------------|
| Case set | Q-VMI + P-* theory | + TK-MHC-01/02, P-BRC-01 scalar controls | H1 must not regress scalar BRC |
| `w_vf` | 44 | **kept 44** | split-heavy H1 value unchanged |
| `w_ldst` | 1 | **kept 1** | same-VF ub_brc stays near-optimal |
| scalar BRC vs vdup | not scored | `w_scalar_brc=0.5 < w_vdup=1.0` | MHC/P-BRC-01 prefer mem BRC |
| TK-MHC-03 | in heatmap | **excluded from HW value** | multilayer gap ≠ grouped-bcast |
| TK-MOE g2 | packing win | tagged **schedule**, not morph | no new Compact↔Expand ISA |
| cast_back | H1 +6 | H1 still +6, but **P0-SW = compiler E2B** | SW before HW |
| fused `vcg*_bcast` | illegal on quant | **still illegal** | unchanged |

Residual checks (all OK): see `heatmaps/partial_ranking.json`.

---

## 2. Re-scored value tables

Score units unchanged. Positive Δ = oracle cheaper than current.

### 2.1 Grouped expand (R3/R9)

| Case | Current | Current score | `vgroup_bcast` Δ | `vcg*_bcast` | B2 note |
|------|---------|--------------:|-----------------:|---------------:|---------|
| Q-VMI-01 per_token 2-VF | ub_brc | 46 | **+44** | illegal | **still P0 HW** — ASC parity does not erase VMI split tax |
| Q-VMI-01 same-VF | ub_brc | 2 | 0 | illegal | compiler KeepLive enough |
| Q-VMI-02 per_block | ub_brc | 1 | 0 | illegal | HW uplift small; ASC ~1.0× |
| Q-VMI-03 cast_back | vbrc | 8 | **+6** | illegal | prefer **compiler E2B** (ASC twin) before ISA |

### 2.2 Scalar broadcast controls (R1)

| Case | Current | Best | `vgroup_bcast` | B2 note |
|------|---------|------|----------------|---------|
| TK-MHC-01 post | scalar_brc_ld | scalar_brc_ld (0.5) | irrelevant | ASC ~1.0×; not an H1 customer |
| TK-MHC-02 pre_apply_mix | scalar_brc_ld | scalar_brc_ld | irrelevant | same |
| P-BRC-01 | scalar_brc_ld | scalar_brc_ld | irrelevant | +1% CCE→DSL control |

### 2.3 MoE packing (not morph)

| Case | Evidence | B2 note |
|------|----------|---------|
| TK-MOE-01 g=1 | ~1.04× ASC | VL64 parity control |
| TK-MOE-02 g=2 | ~1.35× ASC (camodel) | schedule/packing win; do not sell as `vgroup_bcast` |
| TK-MOE-03 group_count | ~5.3× ASC SIMT | `vdhist` control |

---

## 3. Best-G after partial calibration

No change from B1 on MX-aligned G:

| Mode | Best G | Confidence shift |
|------|--------|------------------|
| per_token | **G=8** | confirmed (packed near ASC; H1 still targets split) |
| per_block | **G=4** | confirmed (same-VF ub_brc) |
| cast_back | **G=8** | confirmed; SW E2B first |
| topk | **g=2** over g=1 | confirmed measured packing, not morph |

---

## 4. Refined ISA / SW shortlist

| Priority | Candidate | B1 → B2 | Confidence | Gate |
|----------|-----------|---------|------------|------|
| **P0-SW** | Compiler StageSplit + E2B on cast_back / KeepLive | **promoted above HW** for cast_back | High | Q-VMI-03 ASC twin; no new ISA needed for win |
| **P0-HW** | `vgroup_bcast` | **retained** | High on Q-VMI-01 split; Low-Medium on Q-VMI-02 | wins seeded+partial on Q-VMI-01; no regression on TK-MHC/P-BRC-01 |
| **P1-morph** | Direct group reduce (`vcg*` / store) for P-RED-01 class | **clarified** as morph, not fused bcast | High | P-RED-01 +352% vs P-RED-01B witness |
| **P1-research** | fused `vcg*_bcast` | **demoted / research-only** | Low on locked set | still illegal across quant reciprocal/encode |
| **P2** | Multi-VLane group reduce | unchanged | Medium | need ≥2 production C-beyond-VLane hits |
| **P3** | Masked-recompute lowering (SW) | unchanged | Low HW | coverage gap |
| **Out of scope for this HW track** | TK-MHC-03 multilayer, TK-MOE packing | excluded / reclassified | — | schedule/stack, not layout morph |

### Architecture ask (refined)

1. **Software first:** auto StageSplit / MaterializeBoundary + E2B for memory-resident compact scales (cast_back, same-VF quant).
2. **Hardware:** one reg-resident **`vgroup_bcast {group=C}`** at ~PIPE_V cost to remove VF-split materialize on produce→apply pipelines where KeepLive cannot hold compact partials across reciprocal/encode.
3. Do **not** prioritize a bare `reduce+broadcast` fuse for current quant graphs; if fused, it must accept intervening reciprocal/encode or be specified as `group_bcast` after that transform.

---

## 5. Coverage projection (405-row TileKernels matrix)

| Candidate | Affected supported rows (qualitative) | Not counted |
|-----------|----------------------------------------|-------------|
| H1 `vgroup_bcast` | split-heavy per_token (+ fused RT), some cast_back if EXU contended | MHC post/pre (scalar), topk/group_count, swiglu MVP, multilayer |
| Compiler E2B | cast_back (8), per_block same-VF (16), per_token same-VF subset | — |
| Direct group reduce | future Amax/block-max style ports | current packed per_token already uses `vcmax`/group paths |

Exact heatmap counts: wave-1 path variants offline-complete (22/22); device msprof pending.

---

## 6. Calibration status

**Current:** `target_caps_a5.calibrated.yaml` — `calibration: calibrated`,
level **`soft_anchor_wave1_offline`** (2026-08-08).

Evidence:
- Wave-1 22/22 offline_pass + B2 claims OK ([`heatmaps/wave1_fit.json`](heatmaps/wave1_fit.json))
- ASC/VMI + 0804 anchors ([`heatmaps/measured_anchors.json`](heatmaps/measured_anchors.json))
- Gate report ([`heatmaps/calibration_report.json`](heatmaps/calibration_report.json)) — all gates OK
- Re-scored cases ([`heatmaps/calibrated_ranking.json`](heatmaps/calibrated_ranking.json))

Hard device msprof path-variant ranks are **not** in yet (`device_msprof: false`).
Re-run `scripts/calibrate.py` after NPU collection to promote to hard calibration.

### Still open beyond soft calibration

- [x] Generate identical-contract variants for **wave-1** (22 cells)
- [x] Soft-calibrate TargetCaps from anchors + wave-1 ordinal ranks
- [x] Wave-2 (46) + full L1 matrices (70 cells) offline
- [ ] Device compile + correctness + msprof/CA ranks (`measure_status` still `skipped_no_npu`)
- [ ] Hard-fit `w_*` to measured rank order; bump `calibration_level` → `hard_msprof`

### Wave-1 offline confirmation (2026-08-08)

| Claim | Result |
|-------|--------|
| H1 value on split-heavy per_token | **OK** — split_vf@46 vs keeplive_vbrc@8 |
| same-VF ub_brc near-optimal | **OK** — per_block compact@1.0 |
| cast_back prefer E2B/SW over vbrc | **OK** — ub_brc@2 vs vbrc@8 |

### Wave-2 offline confirmation

See [`heatmaps/wave2_fit.json`](heatmaps/wave2_fit.json): BlkScaleMul/MXFP4
consumers prefer compact/UB over vselr; forced split remains expensive.
Hard msprof still blocked — [`heatmaps/hard_calibration_blocked.md`](heatmaps/hard_calibration_blocked.md).


---

## 7. Diff summary (one line)

B1’s **`vgroup_bcast` P0** survives partial calibration for **split-heavy quant**; cast_back and same-VF cases move **SW StageSplit/E2B ahead of new ISA**; MHC/MoE anchors become **controls**, not HW customers.
