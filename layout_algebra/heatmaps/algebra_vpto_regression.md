# Algebra → PTOAS VPTO regression

- rows: **144** · ok: **144** · fail: **0**
- by kind: `{'compile_ok': 61, 'skip': 21, 'reject': 54, 'emit_ok': 8}`
- scope: gallery ∪ online enum ∪ auto_infer on `.pto` + DSL VMI
- by vmi tag: `{'pto': {'ok': 124, 'fail': 0}, 'dsl': {'ok': 20, 'fail': 0}}`

## Per pattern

| Pattern | ok | fail |
|---|---:|---:|
| P-BRC-02 | 17 | 0 |
| P-GATH-01 | 6 | 0 |
| P-ID-01 | 5 | 0 |
| P-INT-01 | 6 | 0 |
| P-NZ-01 | 16 | 0 |
| P-PACK-02 | 6 | 0 |
| P-RED-01 | 16 | 0 |
| Q-CI-PT-01 | 6 | 0 |
| Q-VMI-01 | 41 | 0 |
| Q-VMI-03 | 16 | 0 |
| TK-MHC-RED-01 | 9 | 0 |

| Pattern | Path | VMI | Status | Expect | OK | Detail |
|---|---|---|---|---|---|---|
| Q-VMI-01 | dual_legacy_vs_auto | pto | — | compile_ok | PASS | legacy=vselr vs auto=vdup (KeepLive+vbrc) via PTOAS layout modes |
| Q-VMI-01 | ptoas_current | pto | — | skip | PASS | baseline slot — not algebra-driven (pto) |
| Q-VMI-01 | compact_st_brc | pto | missing_lowering | reject | PASS | rejected as expected |
| Q-VMI-01 | compact_st_e2b | pto | legal | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | keeplive_vbrc | pto | partial_legalize | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | keeplive_vselr | pto | partial_legalize | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | masked_recompute | pto | missing_lowering | reject | PASS | rejected as expected |
| Q-VMI-01 | oracle_vgroup_bcast | pto | proposed_hw | skip | PASS | proposed_hw — not a current PTOAS contract |
| Q-VMI-01 | split_vf | pto | legal_manual | compile_ok | PASS | compile+contract ok · VF×2 |
| Q-VMI-01 | infer_keeplive_vbrc | pto | partial_legalize | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | infer_keeplive_vselr | pto | partial_legalize | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | infer_masked_recompute | pto | missing_lowering | reject | PASS | rejected as expected |
| Q-VMI-01 | infer_materialize_brc | pto | missing_lowering | reject | PASS | rejected as expected |
| Q-VMI-01 | infer_materialize_e2b | pto | legal | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | infer_proposed_vgroup_bcast | pto | proposed_hw | skip | PASS | proposed_hw |
| Q-VMI-01 | infer_stagesplit_e2b | pto | legal | compile_ok | PASS | compile+contract ok · VF×2 |
| Q-VMI-01 | auto_keeplive_vbrc | pto | legal | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | auto_keeplive_vselr | pto | legal | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | auto_materialize_brc | pto | missing_lowering | reject | PASS | rejected as expected |
| Q-VMI-01 | auto_materialize_e2b_vf | pto | legal | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | auto_stagesplit_e2b | pto | legal | compile_ok | PASS | compile+contract ok · VF×2 |
| Q-VMI-01 | ptoas_current@dsl | dsl | — | skip | PASS | baseline slot — not algebra-driven (dsl) |
| Q-VMI-01 | compact_st_brc@dsl | dsl | missing_lowering | reject | PASS | rejected as expected |
| Q-VMI-01 | compact_st_e2b@dsl | dsl | legal | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | keeplive_vbrc@dsl | dsl | partial_legalize | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | keeplive_vselr@dsl | dsl | partial_legalize | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | masked_recompute@dsl | dsl | missing_lowering | reject | PASS | rejected as expected |
| Q-VMI-01 | oracle_vgroup_bcast@dsl | dsl | proposed_hw | skip | PASS | proposed_hw — not a current PTOAS contract |
| Q-VMI-01 | split_vf@dsl | dsl | legal_manual | compile_ok | PASS | compile+contract ok · VF×2 |
| Q-VMI-01 | infer_keeplive_vbrc@dsl | dsl | partial_legalize | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | infer_keeplive_vselr@dsl | dsl | partial_legalize | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | infer_masked_recompute@dsl | dsl | missing_lowering | reject | PASS | rejected as expected |
| Q-VMI-01 | infer_materialize_brc@dsl | dsl | missing_lowering | reject | PASS | rejected as expected |
| Q-VMI-01 | infer_materialize_e2b@dsl | dsl | legal | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | infer_proposed_vgroup_bcast@dsl | dsl | proposed_hw | skip | PASS | proposed_hw |
| Q-VMI-01 | infer_stagesplit_e2b@dsl | dsl | legal | compile_ok | PASS | compile+contract ok · VF×2 |
| Q-VMI-01 | auto_keeplive_vbrc@dsl | dsl | legal | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | auto_keeplive_vselr@dsl | dsl | legal | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | auto_materialize_brc@dsl | dsl | missing_lowering | reject | PASS | rejected as expected |
| Q-VMI-01 | auto_materialize_e2b_vf@dsl | dsl | legal | compile_ok | PASS | compile+contract ok |
| Q-VMI-01 | auto_stagesplit_e2b@dsl | dsl | legal | compile_ok | PASS | compile+contract ok · VF×2 |
| Q-CI-PT-01 | ptoas_current | pto | — | skip | PASS | baseline slot — not algebra-driven (pto) |
| Q-CI-PT-01 | brc_load | pto | legal | reject | PASS | rejected as expected |
| Q-CI-PT-01 | exu_pack_norm | pto | legal | reject | PASS | rejected as expected |
| Q-CI-PT-01 | vdupv_pk4 | pto | legal | reject | PASS | rejected as expected |
| Q-CI-PT-01 | infer_identity | pto | legal | compile_ok | PASS | compile ok |
| Q-CI-PT-01 | auto_identity | pto | legal | compile_ok | PASS | compile ok |
| P-BRC-02 | ptoas_current | pto | — | skip | PASS | baseline slot — not algebra-driven (pto) |
| P-BRC-02 | exu_expand | pto | legal | reject | PASS | rejected as expected |
| P-BRC-02 | hoist_brc_blk | pto | legal | reject | PASS | rejected as expected |
| P-BRC-02 | host_tile | pto | control_only | skip | PASS | status=control_only |
| P-BRC-02 | per_row_reload | pto | legal | reject | PASS | rejected as expected |
| P-BRC-02 | infer_keeplive_vbrc | pto | partial_legalize | reject | PASS | rejected as expected |
| P-BRC-02 | infer_keeplive_vselr | pto | partial_legalize | compile_ok | PASS | compile+contract ok |
| P-BRC-02 | infer_masked_recompute | pto | missing_lowering | reject | PASS | rejected as expected |
| P-BRC-02 | infer_materialize_brc | pto | missing_lowering | reject | PASS | rejected as expected |
| P-BRC-02 | infer_materialize_e2b | pto | legal | reject | PASS | rejected as expected |
| P-BRC-02 | infer_proposed_vgroup_bcast | pto | proposed_hw | skip | PASS | status=proposed_hw |
| P-BRC-02 | infer_stagesplit_e2b | pto | legal | reject | PASS | rejected as expected |
| P-BRC-02 | auto_keeplive_vbrc | pto | legal | reject | PASS | rejected as expected |
| P-BRC-02 | auto_keeplive_vselr | pto | legal | compile_ok | PASS | compile+contract ok |
| P-BRC-02 | auto_materialize_brc | pto | missing_lowering | reject | PASS | rejected as expected |
| P-BRC-02 | auto_materialize_e2b_vf | pto | legal | reject | PASS | rejected as expected |
| P-BRC-02 | auto_stagesplit_e2b | pto | legal | reject | PASS | rejected as expected |
| P-RED-01 | ptoas_current | pto | — | skip | PASS | baseline slot — not algebra-driven (pto) |
| P-RED-01 | direct_vcgmax | pto | legal_if_32b | emit_ok | PASS | template emits VPTO |
| P-RED-01 | fold_then_vcg | pto | legal | compile_ok | PASS | compile ok |
| P-RED-01 | workaround_vcmax_tree | pto | legal_but_not_min | compile_ok | PASS | compile ok |
| P-RED-01 | infer_keeplive_vbrc | pto | partial_legalize | compile_ok | PASS | compile+contract ok |
| P-RED-01 | infer_keeplive_vselr | pto | partial_legalize | compile_ok | PASS | compile+contract ok |
| P-RED-01 | infer_masked_recompute | pto | missing_lowering | reject | PASS | rejected as expected |
| P-RED-01 | infer_materialize_brc | pto | missing_lowering | reject | PASS | rejected as expected |
| P-RED-01 | infer_materialize_e2b | pto | legal | reject | PASS | rejected as expected |
| P-RED-01 | infer_proposed_vgroup_bcast | pto | proposed_hw | skip | PASS | status=proposed_hw |
| P-RED-01 | infer_stagesplit_e2b | pto | legal | reject | PASS | rejected as expected |
| P-RED-01 | auto_keeplive_vbrc | pto | legal | compile_ok | PASS | compile+contract ok |
| P-RED-01 | auto_keeplive_vselr | pto | legal | compile_ok | PASS | compile+contract ok |
| P-RED-01 | auto_materialize_brc | pto | missing_lowering | reject | PASS | rejected as expected |
| P-RED-01 | auto_materialize_e2b_vf | pto | legal | reject | PASS | rejected as expected |
| P-RED-01 | auto_stagesplit_e2b | pto | legal | reject | PASS | rejected as expected |
| P-INT-01 | ptoas_current | pto | — | skip | PASS | baseline slot — not algebra-driven (pto) |
| P-INT-01 | lsu_fused | pto | legal | compile_ok | PASS | compile ok |
| P-INT-01 | norm_exu | pto | legal | compile_ok | PASS | compile ok |
| P-INT-01 | paired_only | pto | legal | emit_ok | PASS | template emits VPTO |
| P-INT-01 | infer_intlv_pair | pto | legal | compile_ok | PASS | compile ok |
| P-INT-01 | auto_identity | pto | legal | compile_ok | PASS | compile ok |
| P-PACK-02 | ptoas_current | pto | — | skip | PASS | baseline slot — not algebra-driven (pto) |
| P-PACK-02 | exu_pack_norm | pto | legal | reject | PASS | rejected as expected |
| P-PACK-02 | part_pk4 | pto | legal | emit_ok | PASS | template emits VPTO |
| P-PACK-02 | unpk4_roundtrip_ctrl | pto | legal | emit_ok | PASS | template emits VPTO |
| P-PACK-02 | infer_identity | pto | legal | compile_ok | PASS | compile ok |
| P-PACK-02 | auto_identity | pto | legal | compile_ok | PASS | compile ok |
| P-GATH-01 | ptoas_current | pto | — | skip | PASS | baseline slot — not algebra-driven (pto) |
| P-GATH-01 | materialize | pto | legal | reject | PASS | rejected as expected |
| P-GATH-01 | vgather2 | pto | legal | emit_ok | PASS | template emits VPTO |
| P-GATH-01 | vselr | pto | legal | emit_ok | PASS | template emits VPTO |
| P-GATH-01 | infer_identity | pto | legal | compile_ok | PASS | compile ok |
| P-GATH-01 | auto_identity | pto | legal | compile_ok | PASS | compile ok |
| P-NZ-01 | ptoas_current | pto | — | skip | PASS | baseline slot — not algebra-driven (pto) |
| P-NZ-01 | block_stride | pto | legal | emit_ok | PASS | template emits VPTO |
| P-NZ-01 | explicit_transpose | pto | legal | reject | PASS | rejected as expected |
| P-NZ-01 | vsstb | pto | legal | emit_ok | PASS | template emits VPTO |
| P-NZ-01 | infer_keeplive_vbrc | pto | partial_legalize | compile_ok | PASS | compile+contract ok |
| P-NZ-01 | infer_keeplive_vselr | pto | partial_legalize | compile_ok | PASS | compile+contract ok |
| P-NZ-01 | infer_masked_recompute | pto | missing_lowering | reject | PASS | rejected as expected |
| P-NZ-01 | infer_materialize_brc | pto | missing_lowering | reject | PASS | rejected as expected |
| P-NZ-01 | infer_materialize_e2b | pto | legal | reject | PASS | rejected as expected |
| P-NZ-01 | infer_proposed_vgroup_bcast | pto | proposed_hw | skip | PASS | status=proposed_hw |
| P-NZ-01 | infer_stagesplit_e2b | pto | legal | reject | PASS | rejected as expected |
| P-NZ-01 | auto_keeplive_vbrc | pto | legal | compile_ok | PASS | compile+contract ok |
| P-NZ-01 | auto_keeplive_vselr | pto | legal | compile_ok | PASS | compile+contract ok |
| P-NZ-01 | auto_materialize_brc | pto | missing_lowering | reject | PASS | rejected as expected |
| P-NZ-01 | auto_materialize_e2b_vf | pto | legal | reject | PASS | rejected as expected |
| P-NZ-01 | auto_stagesplit_e2b | pto | legal | reject | PASS | rejected as expected |
| P-ID-01 | ptoas_current | pto | — | skip | PASS | baseline slot — not algebra-driven (pto) |
| P-ID-01 | keeplive | pto | legal | compile_ok | PASS | compile ok |
| P-ID-01 | spurious_materialize | pto | legal_but_worse | reject | PASS | rejected as expected |
| P-ID-01 | infer_identity | pto | legal | compile_ok | PASS | compile ok |
| P-ID-01 | auto_identity | pto | legal | compile_ok | PASS | compile ok |
| Q-VMI-03 | ptoas_current | pto | — | skip | PASS | baseline slot — not algebra-driven (pto) |
| Q-VMI-03 | compact_ld_vbrc | pto | partial_legalize | reject | PASS | rejected as expected |
| Q-VMI-03 | direct_e2b | pto | legal | reject | PASS | rejected as expected |
| Q-VMI-03 | vselr | pto | partial_legalize | compile_ok | PASS | compile+contract ok |
| Q-VMI-03 | infer_keeplive_vbrc | pto | partial_legalize | reject | PASS | rejected as expected |
| Q-VMI-03 | infer_keeplive_vselr | pto | partial_legalize | compile_ok | PASS | compile+contract ok |
| Q-VMI-03 | infer_masked_recompute | pto | missing_lowering | reject | PASS | rejected as expected |
| Q-VMI-03 | infer_materialize_brc | pto | missing_lowering | reject | PASS | rejected as expected |
| Q-VMI-03 | infer_materialize_e2b | pto | legal | reject | PASS | rejected as expected |
| Q-VMI-03 | infer_proposed_vgroup_bcast | pto | proposed_hw | skip | PASS | status=proposed_hw |
| Q-VMI-03 | infer_stagesplit_e2b | pto | legal | reject | PASS | rejected as expected |
| Q-VMI-03 | auto_keeplive_vbrc | pto | legal | reject | PASS | rejected as expected |
| Q-VMI-03 | auto_keeplive_vselr | pto | legal | compile_ok | PASS | compile+contract ok |
| Q-VMI-03 | auto_materialize_brc | pto | missing_lowering | reject | PASS | rejected as expected |
| Q-VMI-03 | auto_materialize_e2b_vf | pto | missing_lowering | reject | PASS | rejected as expected |
| Q-VMI-03 | auto_stagesplit_e2b | pto | missing_lowering | reject | PASS | rejected as expected |
| TK-MHC-RED-01 | ptoas_current | pto | — | skip | PASS | baseline slot — not algebra-driven (pto) |
| TK-MHC-RED-01 | keeplive | pto | legal | compile_ok | PASS | compile ok |
| TK-MHC-RED-01 | materialize_inner | pto | legal | compile_ok | PASS | compile+contract ok |
| TK-MHC-RED-01 | split_outer | pto | legal | compile_ok | PASS | compile ok |
| TK-MHC-RED-01 | infer_identity | pto | legal | compile_ok | PASS | compile ok |
| TK-MHC-RED-01 | auto_mhc_inner | pto | legal | compile_ok | PASS | compile+contract ok |
| TK-MHC-RED-01 | auto_mhc_keeplive | pto | legal | compile_ok | PASS | compile+contract ok |
| TK-MHC-RED-01 | auto_mhc_split_b2 | pto | legal | compile_ok | PASS | compile ok |
| TK-MHC-RED-01 | auto_mhc_split_b4 | pto | legal | compile_ok | PASS | compile ok |
