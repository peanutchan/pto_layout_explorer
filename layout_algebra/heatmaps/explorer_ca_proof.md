# Explorer CA proof table (Phase 1.5)

Generated: `2026-08-10T07:49:06.682151+00:00`

- rows: **44** · proven: **3** · wave1-mapped: **7** · unmapped: **24** · blocked: **3**
- gate: `accept path iff Legal ∧ compile_ok ∧ correctness_ok ∧ metrics`

| Pattern | Path | Catalog | Wave-1 cell | compile | correct | cycles | elem/cyc | ex_ipc | CA status |
|---|---|---|---|---|---|---|---|---|---|
| Q-VMI-01 | ptoas_current | compiler_baseline | — | — | — | — | — | — | baseline_emit_only |
| Q-VMI-01 | compact_st_brc | missing_lowering | — | no | no | — | — | — | ca_blocked |
| Q-VMI-01 | compact_st_e2b | legal | per_token__compact_st_brc_e2b_ld__G8 | yes | yes | 1140 | 1.796 | 0.2737 | proven |
| Q-VMI-01 | keeplive_vbrc | partial_legalize | per_token__keeplive_vbrc__G8 | yes | yes | 1071 | 1.912 | 0.5453 | path_mismatch |
| Q-VMI-01 | keeplive_vselr | partial_legalize | per_token__keeplive_vselr__G8 | — | — | — | — | — | mapped_unmeasured |
| Q-VMI-01 | split_vf | legal_manual | per_token__split_vf__G8 | yes | yes | 1140 | 1.796 | 0.2737 | proven |
| Q-VMI-01 | masked_recompute | missing_lowering | — | no | no | — | — | — | ca_blocked |
| Q-VMI-01 | oracle_vgroup_bcast | proposed_hw | — | no | no | — | — | — | ca_blocked |
| Q-CI-PT-01 | ptoas_current | compiler_baseline | — | — | — | — | — | — | baseline_emit_only |
| Q-CI-PT-01 | vdupv_pk4 | legal | — | — | — | — | — | — | unmapped |
| Q-CI-PT-01 | brc_load | legal | — | — | — | — | — | — | unmapped |
| Q-CI-PT-01 | exu_pack_norm | legal | — | — | — | — | — | — | unmapped |
| P-BRC-02 | ptoas_current | compiler_baseline | — | — | — | — | — | — | baseline_emit_only |
| P-BRC-02 | hoist_brc_blk | legal | — | — | — | — | — | — | unmapped |
| P-BRC-02 | per_row_reload | legal | — | — | — | — | — | — | unmapped |
| P-BRC-02 | exu_expand | legal | — | — | — | — | — | — | unmapped |
| P-BRC-02 | host_tile | control_only | — | — | — | — | — | — | unmapped |
| P-RED-01 | ptoas_current | compiler_baseline | — | — | — | — | — | — | baseline_emit_only |
| P-RED-01 | workaround_vcmax_tree | legal_but_not_min | — | — | — | — | — | — | unmapped |
| P-RED-01 | direct_vcgmax | legal_if_32b | — | — | — | — | — | — | unmapped |
| P-RED-01 | fold_then_vcg | legal | — | — | — | — | — | — | unmapped |
| P-INT-01 | ptoas_current | compiler_baseline | — | — | — | — | — | — | baseline_emit_only |
| P-INT-01 | lsu_fused | legal | — | — | — | — | — | — | unmapped |
| P-INT-01 | norm_exu | legal | — | — | — | — | — | — | unmapped |
| P-INT-01 | paired_only | legal | — | — | — | — | — | — | unmapped |
| P-PACK-02 | ptoas_current | compiler_baseline | — | — | — | — | — | — | baseline_emit_only |
| P-PACK-02 | part_pk4 | legal | — | — | — | — | — | — | unmapped |
| P-PACK-02 | exu_pack_norm | legal | — | — | — | — | — | — | unmapped |
| P-PACK-02 | unpk4_roundtrip_ctrl | legal | — | — | — | — | — | — | unmapped |
| P-GATH-01 | ptoas_current | compiler_baseline | — | — | — | — | — | — | baseline_emit_only |
| P-GATH-01 | vgather2 | legal | — | — | — | — | — | — | unmapped |
| P-GATH-01 | vselr | legal | — | — | — | — | — | — | unmapped |
| P-GATH-01 | materialize | legal | — | — | — | — | — | — | unmapped |
| P-NZ-01 | ptoas_current | compiler_baseline | — | — | — | — | — | — | baseline_emit_only |
| P-NZ-01 | vsstb | legal | — | — | — | — | — | — | unmapped |
| P-NZ-01 | block_stride | legal | — | — | — | — | — | — | unmapped |
| P-NZ-01 | explicit_transpose | legal | — | — | — | — | — | — | unmapped |
| P-ID-01 | ptoas_current | compiler_baseline | — | — | — | — | — | — | baseline_emit_only |
| P-ID-01 | keeplive | legal | — | — | — | — | — | — | unmapped |
| P-ID-01 | spurious_materialize | legal_but_worse | — | — | — | — | — | — | unmapped |
| Q-VMI-03 | ptoas_current | compiler_baseline | — | — | — | — | — | — | baseline_emit_only |
| Q-VMI-03 | direct_e2b | legal | cast_back__compact_st_brc_e2b_ld__G8 | yes | yes | 608 | 3.368 | 0.2895 | proven |
| Q-VMI-03 | compact_ld_vbrc | partial_legalize | cast_back__keeplive_vbrc__G8 | yes | yes | 736 | 2.783 | 0.4348 | path_mismatch |
| Q-VMI-03 | vselr | partial_legalize | cast_back__keeplive_vselr__G8 | — | — | — | — | — | mapped_unmeasured |

## Legend

- **proven** — wave-1 factory compiled, correctness passed, opsim metrics on disk
- **mapped_unmeasured** — factory exists but no `metrics.json` yet
- **unmapped** — catalog path with no wave-1 cell (theory only)
- **ca_blocked** — missing_lowering / proposed HW
- **baseline_emit_only** — `ptoas_current` dump lane (not a morph path)
