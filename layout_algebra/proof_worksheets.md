# L0 proof worksheets

Auto-generated from locked IDs + offline L1/L2 fits.
Measured CA/msprof fields stay empty until an Ascend NPU host is available.

Count: **57** locked IDs (CAST expanded to 16 dtype pairs).

| ID | Rules | Validity | Legal set | Min-cost claim | Measured | Status |
|----|-------|----------|-----------|----------------|----------|--------|
| `Q-CI-PT-01` | R1 | offline_ok | `scalar_brc_ld`, `scalar_vdup` | R1:scalar_brc_ld | — | offline_partial |
| `Q-CI-PT-02` | R0,R1,R5 | TBD | TBD | TBD | — | stub |
| `Q-CI-CAST-00` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-01` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-02` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-03` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-04` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-05` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-06` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-07` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-08` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-09` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-10` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-11` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-12` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-13` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-14` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-CI-CAST-15` | R5,R6 | family_via_R5R6 | pack/part candidates (shared) | see P-PACK-01..04 / CAST CI | — | offline_partial |
| `Q-VMI-01` | R3,R3+R9 | L1+L2_offline_ok | `compact_st_brc_e2b_ld`, `host_tile`, `keeplive_exu`, `keeplive_vbrc`, `keeplive_vselr`, `split_vf` | R3:compact_st_brc_e2b_ld; R3+R9:compact_st_brc_e2b_ld; L2:`oracle_vgroup_bcast` | — | offline_partial |
| `Q-VMI-02` | R3,R3+R9 | L1+L2_offline_ok | `compact_st_brc_e2b_ld`, `host_tile`, `keeplive_exu`, `keeplive_vbrc`, `keeplive_vselr`, `split_vf` | R3:compact_st_brc_e2b_ld; R3+R9:compact_st_brc_e2b_ld; L2:`oracle_vgroup_bcast` | — | offline_partial |
| `Q-VMI-03` | R3,R3+R9 | L1+L2_offline_ok | `compact_st_brc_e2b_ld`, `host_tile`, `keeplive_exu`, `keeplive_vbrc`, `keeplive_vselr`, `split_vf` | R3:compact_st_brc_e2b_ld; R3+R9:compact_st_brc_e2b_ld; L2:`ub_brc` | — | offline_partial |
| `Q-VMI-04` | R2,R3,R5,R9 | TBD | TBD | TBD | — | stub |
| `TK-MHC-01` | R1 | offline_ok | `scalar_brc_ld`, `scalar_vdup` | R1:scalar_brc_ld | — | offline_partial |
| `TK-MHC-02` | R1 | offline_ok | `scalar_brc_ld`, `scalar_vdup` | R1:scalar_brc_ld | — | offline_partial |
| `TK-MHC-03` | R0,R1 | TBD | TBD | TBD | — | stub |
| `TK-MOE-01` | R0 | TBD | TBD | TBD | — | stub |
| `TK-MOE-02` | R0 | TBD | TBD | TBD | — | stub |
| `TK-MOE-03` | R0 | TBD | TBD | TBD | — | stub |
| `TK-SWI-01` | R0,R5 | TBD | TBD | TBD | — | stub |
| `P-BRC-01` | R1 | offline_ok | `scalar_brc_ld`, `scalar_vdup` | R1:scalar_brc_ld | — | offline_partial |
| `P-BRC-02` | R3 | L1+L2_offline_ok | `compact_st_brc_e2b_ld`, `host_tile`, `keeplive_vbrc`, `keeplive_vselr` | R3:compact_st_brc_e2b_ld; L2:`ub_brc` | — | offline_partial |
| `P-BRC-03` | R3 | offline_ok | `compact_st_brc_e2b_ld`, `host_tile`, `keeplive_vbrc`, `keeplive_vselr` | R3:compact_st_brc_e2b_ld | — | offline_partial |
| `P-BRC-04` | R3+R9 | L1+L2_offline_ok | `compact_st_brc_e2b_ld`, `keeplive_exu`, `keeplive_vbrc`, `keeplive_vselr`, `split_vf` | R3+R9:compact_st_brc_e2b_ld; L2:`oracle_vgroup_bcast` | — | offline_partial |
| `P-RED-01` | R2 | offline_ok | `direct_vcg`, `fold_vcg`, `masked_workaround`, `materialize_reduce` | TBD | — | offline_partial |
| `P-RED-01B` | R2 | offline_ok | `direct_vcg`, `fold_vcg`, `masked_workaround`, `materialize_reduce` | R2:direct_vcg | — | offline_partial |
| `P-RED-02` | R2,R6 | TBD | TBD | TBD | — | stub |
| `P-QUANT-01` | R2 | offline_ok | `direct_vcg`, `fold_vcg`, `masked_workaround`, `materialize_reduce` | R2:direct_vcg | — | offline_partial |
| `P-QUANT-02` | R4 | offline_ok | `lsu_dintlv_intlv`, `norm_exu_shuffle` | R4:lsu_dintlv_intlv | — | offline_partial |
| `P-QUANT-03` | R2,R4,R5 | TBD | TBD | TBD | — | stub |
| `P-QUANT-04` | R2,R4,R5 | TBD | TBD | TBD | — | stub |
| `P-INT-01` | R4 | offline_ok | `lsu_dintlv_intlv`, `norm_exu_shuffle` | R4:lsu_dintlv_intlv | — | offline_partial |
| `P-INT-02` | R4 | offline_ok | `lsu_dintlv_intlv`, `norm_exu_shuffle` | R4:lsu_dintlv_intlv | — | offline_partial |
| `P-INT-03` | R4 | offline_ok | `lsu_dintlv_intlv`, `norm_exu_shuffle` | R4:lsu_dintlv_intlv | — | offline_partial |
| `P-INT-04` | R4 | offline_ok | `lsu_dintlv_intlv`, `norm_exu_shuffle` | R4:lsu_dintlv_intlv | — | offline_partial |
| `P-PACK-01` | R5+R6 | offline_ok | `exu_pack_norm`, `lsu_pk_unpk_part` | R5+R6:lsu_pk_unpk_part | — | offline_partial |
| `P-PACK-02` | R5+R6 | offline_ok | `exu_pack_norm`, `lsu_pk_unpk_part` | R5+R6:lsu_pk_unpk_part | — | offline_partial |
| `P-PACK-03` | R5+R6 | offline_ok | `exu_pack_norm`, `lsu_pk_unpk_part` | R5+R6:lsu_pk_unpk_part | — | offline_partial |
| `P-PACK-04` | R5+R6 | offline_ok | `exu_pack_norm`, `lsu_pk_unpk_part` | R5+R6:lsu_pk_unpk_part | — | offline_partial |
| `P-GATH-01` | R7 | TBD | TBD | TBD | — | stub |
| `P-GATH-02` | R7 | TBD | TBD | TBD | — | stub |
| `P-GATH-03` | R7 | TBD | TBD | TBD | — | stub |
| `P-NZ-01` | R8 | TBD | TBD | TBD | — | stub |
| `P-NZ-02` | R8 | TBD | TBD | TBD | — | stub |
| `P-NZ-03` | R8 | TBD | TBD | TBD | — | stub |
| `P-ID-01` | R0 | TBD | TBD | TBD | — | stub |
| `P-ID-02` | R0 | TBD | TBD | TBD | — | stub |
| `P-ID-03` | R0 | TBD | TBD | TBD | — | stub |

Summary: **38** offline_partial, **19** stub (await L1 coverage or device).

## Fill protocol

For each ID (from `benchmark_catalog.md` §7):

1. Logical graph G_b
2. AcceptedLayouts intersection
3. Legal(b) under TargetCaps
4. Validity proof sketch
5. argmin cost among Legal(b); attach CA/msprof rank

Related: L1 [`heatmaps/l1_fit.json`](heatmaps/l1_fit.json),
L2 [`heatmaps/path_variants.jsonl`](heatmaps/path_variants.jsonl).
Env block: [`heatmaps/hard_calibration_blocked.md`](heatmaps/hard_calibration_blocked.md).

