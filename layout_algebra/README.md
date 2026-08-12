# Layout Algebra artifacts

Companion to [`../rfc_vmi_layout_algebra.md`](../rfc_vmi_layout_algebra.md).

**Start here (problem → layers):**
[`background_layout_inference.md`](background_layout_inference.md) —
current PTOAS/case evidence, what authors must write today vs pass
customization, and what Layout Algebra / cost / solver / `layout_plan`
each claim to solve.

## Layer 1 — Definition (read first)

| Artifact | Description |
|----------|-------------|
| [`layout_types.md`](layout_types.md) | Layout vocabulary + **32B VLane group rule** |
| [`morph_algebra.md`](morph_algebra.md) | Typed morphs + validity lemmas (no cost) |
| [`isa_op_catalog.md`](isa_op_catalog.md) | Fused LD/ST + compute AcceptedLayouts (morph-facing) |
| [`isa_op_catalog.yaml`](isa_op_catalog.yaml) | Machine-readable morph catalog for cost/solver |
| [`mi_op_constraints.md`](mi_op_constraints.md) | **Full MI op × dtype × I/O layout** (grouped) |
| [`mi_op_constraints.yaml`](mi_op_constraints.yaml) | Machine twin of full MI constraints |
| [`benchmark_isa_coverage.md`](benchmark_isa_coverage.md) | Locked-set layout×ISA verify (R0–R9 / Q-* / P-* / TK-*) |
| [`explorer/`](explorer/) | **VF Layout Algebra Explorer** (web + CLI + CA jobs) |

## Layer 2–3 — Cost, CA, HW (consume Layer 1)

| Artifact | Output | Description |
|----------|--------|-------------|
| [`benchmark_catalog.md`](benchmark_catalog.md) | **A / B1 / B2** | Locked CI quant + TileKernels + PTO DSL set |
| [`coverage_matrix.md`](coverage_matrix.md) | **A1** | Lowering-rule coverage vs morph catalog (PTOAS-vmi) |
| [`target_caps_a5.yaml`](target_caps_a5.yaml) / [`target_caps_a5.md`](target_caps_a5.md) | **A2 seed** | Seed TargetCaps + score tables |
| [`target_caps_a5.partial.yaml`](target_caps_a5.partial.yaml) | **A2 partial** | Anchor-calibrated interim |
| [`target_caps_a5.calibrated.yaml`](target_caps_a5.calibrated.yaml) | **A2 → B2** | Soft+opsim calibrated handoff |
| [`scripts/cost_model.py`](scripts/cost_model.py) | **A2 / B1 / B2** | Offline path scorer (Legal paths only, once wired to YAML) |
| [`scripts/calibrate.py`](scripts/calibrate.py) | **A2** | Produce calibrated caps + gates |
| [`ca_regression.md`](ca_regression.md) | **A2** | Regression + calibration status |
| [`hw_exploration_b1.md`](hw_exploration_b1.md) | **B1** | Theory HW exploration |
| [`hw_exploration_b2.md`](hw_exploration_b2.md) | **B2** | Refined shortlist under calibrated caps |
| [`heatmaps/`](heatmaps/) | A2 | Anchors, fits, opsim CA, path_variants |
| [`verification_checklist.md`](verification_checklist.md) | plan | Verification budget |
| [`proof_worksheets.md`](proof_worksheets.md) | A2 L0 | Locked-ID worksheets |

```bash
# Layer 1: read the four definition files above.

# Layer 2–3 (existing harness; score only after Legal check vs YAML):
python3 scripts/cost_model.py --caps target_caps_a5.calibrated.yaml
bash scripts/run_wave1_ca.sh --critical
python3 scripts/fit_opsim.py
```
