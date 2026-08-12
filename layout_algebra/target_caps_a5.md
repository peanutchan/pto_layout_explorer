# Output A2 — TargetCaps seed (A5)

**Status:** seed (pre CA calibration)  
**File role:** YAML source of truth once copied to `target_caps_a5.yaml` in agent mode.  
**Scorer:** `scripts/cost_model.py` (same — blocked in plan mode; logic mirrored in tables below).

```yaml
target: Ascend950PR_9599
revision: seed-2026-08-08
calibration: pre-ca

physical:
  E_v: { f32: 8, bf16: 16, f16: 16, i8: 32, fp8: 32 }
  VL_per_vreg: { f32: 64, bf16: 128, f16: 128, i8: 256, fp8: 256 }
  vreg_arch: 32
  vreg_budget_fusion: 24
  preg_arch: 8
  preg_budget_fusion: 6
  K_core_profile_max: 4

latency_cyc:
  norm_ld_st: 9
  intlv_st: 12
  arith_pipe_v: 7
  reduce_dup_pipe_v: 7
  vselr_permute: 28
  vgather2: 27
  vgatherb: 21
  vscatter: 17

slide_latency_cyc:
  vcmax: 15
  vcadd: 21
  vcgmax: 15
  vcgadd: 15
  vdintlv: 10
  vintlv: 10
  vpack: 10
  vbrc: 10

issue:
  vlds_norm_per_cyc: 2
  vlds_special_per_cyc: 1
  vsts_per_cyc: 1
  vlds_vsts_pair: "1+1"
  slide_exq0_per_cyc: 1
  arith_dual_per_cyc: 2

ub_bytes_per_cycle:
  rd: 25.0
  wr: 24.0
  effective_wall: 13.0

lsu_dist_modes:
  NORM:    { present: true, mi: 1.0, lat: 9 }
  UNPK:    { present: true, mi: 1.0, lat: 9 }
  DINTLV:  { present: true, mi: 1.0, lat: 9 }
  BRC:     { present: true, mi: 1.0, lat: 9 }
  BRC_BLK: { present: true, mi: 1.0, lat: 9 }
  E2B:     { present: true, mi: 1.0, lat: 9 }
  PK4:     { present: true, mi: 1.0, lat: 9 }
  INTLV:   { present: true, mi: 1.0, lat: 12 }

exu_shuffle_cost:
  vbrc:    { mi: 1, lat: 10, slide_weight: 4.0 }
  vdintlv: { mi: 1, lat: 10, slide_weight: 4.0 }
  vintlv:  { mi: 1, lat: 10, slide_weight: 4.0 }
  vpack:   { mi: 1, lat: 10, slide_weight: 4.0 }
  vselr:   { mi: 1, lat: 28, slide_weight: 4.0, thruput_vs_intlv: 0.25 }

oracle_hw:
  vgroup_bcast: { mi_per_K: 1, lat: 7, dep: 1 }
  vcgmax_bcast: { mi_per_K: 1, lat: 7, dep: 1 }
  vcgadd_bcast: { mi_per_K: 1, lat: 7, dep: 1 }

vf_split_penalty_cyc: 44

layout_score_weights:
  w_slide: 4.0
  w_ldst: 1.0
  w_live: 2.0
  w_vf: 44.0
  tie_break: spill_e2b
```

## Score formula (seed)

```text
cost(ub_brc)              = w_ldst * (1+pad_tax) * K + w_vf * extra_vf
cost(vbrc)                = w_slide * K
cost(vselr)               = w_slide * (K * 4) + w_live * 1
cost(oracle_vgroup_bcast) = (lat_stub / arith) * K
cost(oracle_vcgmax_bcast) = (lat_stub / arith) * K - 0.5 * w_ldst * K
```

Tie-break: prefer `ub_brc` when scores equal (`spill_e2b`).
The scorer filters these formulas through each benchmark's legal-path set.
`oracle_vcgmax_bcast` is **not legal** for quant graphs with reciprocal/encode
between reduce and broadcast, nor for cast-back (which has no group reduce).

## Seed ranking (hand-evaluated, pre-CA)

Weights: `w_slide=4`, `w_ldst=1`, `w_live=2`, `w_vf=44`.

### per_token_cast_g8 (K=2, extra_vf=1, current=`ub_brc`)

| Path | Score | mi | Note |
|------|------:|---:|------|
| oracle_vgroup_bcast | 2.0 | 2 | native bcast stub |
| ub_brc | 46.0 | 4 | 2 + 44·extra_vf — **current**, VF split dominates |
| vbrc | 8.0 | 2 | better than ub if same VF (`extra_vf=0` → ub=2) |
| vselr | 34.0 | 3 | permute tax |

**Insight:** with a forced 2nd VF, seed score prefers **avoiding split** (in-reg) over UB BRC; once `extra_vf=0`, `ub_brc` (2) beats `vbrc` (8) — matches RoT-1 and spill RFC tie-break when keep-live is legal.

### per_token with extra_vf=0 (CI-like / same VF)

| Path | Score |
|------|------:|
| oracle_vgroup_bcast | 2.0 |
| **ub_brc** | **2.0** |
| vbrc | 8.0 |
| vselr | 34.0 |

### per_block_cast_g4 (K=1, extra_vf=0, current=`ub_brc`)

| Path | Score | mi |
|------|------:|---:|
| ub_brc / oracle_vgroup_bcast | 1.0 | 2 / 1 |
| vbrc | 4.0 | 1 |
| vselr | 18.0 | 2 |

### cast_back_g8 (K=2, extra_vf=1, current=`vbrc`)

| Path | Score | Note |
|------|------:|------|
| oracle_vgroup_bcast | 2.0 | provisional native-broadcast uplift |
| vbrc | 8.0 | **current** (ASC twin uses E2B) |
| ub_brc | 46.0 | only if 2nd VF required for E2B |
| ub_e2b same-VF | 2.0 | if scale reload already required |

### Oracle value vs current (provisional B1)

| Case | Current | vs `vgroup_bcast` scoreΔ | `vcgmax_bcast` |
|------|---------|--------------------------:|--------------------------:|
| per_token (2 VF) | ub_brc@46 | +44 | illegal across reciprocal |
| per_token (1 VF) | ub_brc@2 | 0 | illegal across reciprocal |
| per_block | ub_brc@1 | 0 | illegal across reciprocal |
| cast_back | vbrc@8 | +6 | illegal: no reduce |

Positive Δ = oracle cheaper than current (seed units).

## A2 CA regression plan (next)

Locked cases in YAML `ca_regression_cases`. For each path variant:

1. Run camodel / msprof → `elem/cyc`, EX-IPC, LSU vs RVECEX counts.  
2. Compare rank order to seed score.  
3. Update `layout_score_weights` / latencies; set `calibration: calibrated`.  
4. Hand off calibrated caps to **Output B stage 2**.

Measured anchors already available:

- topk g1→g2: elem/cyc 13.67→17.13 ([msprof report](../../../examples/ascend/vmi/topk_gate/msprof_res/camodel_t4_e384_k9_resim_20260806/report.txt))
- quant on-device: per_token ~0.96× ASC, per_block ~0.85–0.88×, cast_back ~1.07×
- pto-vmi `AmaxPerBlockKernel` +352% without `vcgmax` — value of group reduce HW / lowering
