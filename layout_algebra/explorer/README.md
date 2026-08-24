# Layout Algebra Explorer

Compiler-Explorer–style tool for VF layout algebra + CA.

**Next-agent / rule-lab handoff:** [`AGENT_HANDOFF.md`](AGENT_HANDOFF.md).
Q-VMI-01 now opens as a **PTOAS inference lab** (Legal decision tree + rooftop +
θ residual), not as a Compact→Expand→KeepLive morph dump. The 4-column viewer
and auto-infer tables are still there as secondary compiler evidence.

## Mental model (read this first)

| Layer | What it is | What it is *not* |
|-------|------------|------------------|
| Column 1 | **Editable PTO DSL Python** (`ptodsl`, `@pto.jit`) | Handwritten VMI/VPTO |
| Column 2 | **Generated unified VMI IR** — compiler-produced MLIR `pto.vmi.*` | Editable source |
| Column 3 | **Layout algebra** — semantic Compact→Expand→… dataflow bound to VMI ops | PTOAS pass order |
| Column 4 | **Assigned VMI + VPTO** after `layout_plan` apply | Intent MI sketch / CA |

Morph kinds:

- **obligation** (`Compact`, `Pack`) — must already exist in VMI; apply does not invent them
- **transform** (`Expand`, `MaterializeBoundary@scope`, `KeepLive`, `StageSplit`, `Split(axis,B)@scope`) — apply rewrites IR

### Residency override (authoritative)

Use the **Residency override** panel (or morph lines) to force:

| Policy | Morph | Apply rewrite |
|--------|-------|---------------|
| KeepLive | `KeepLive` | Annotate expand / hoist MHC mix-acc out of chunk loop |
| Materialize | `MaterializeBoundary@vf\|inner\|outer\|stage` | ST→LD expand, or keep/ensure inner spill + mem_bar |
| Split | `Split(i_mhc,B)@outer` | Factor `scf.for` + materialize once per outer tile |
| Stage cut | `StageSplit` / `@stage` | Cut `pto.vecscope` at compact-store→expand |

Override wins over auto. Fail closed if rewrite cannot emit matching IR.

Fixture for MHC reducer residency: `templates/TK-MHC-RED-01.pto`.

The UI shows line-numbered provenance:

```text
PTO DSL line → generated VMI line → algebra morph → VPTO evidence line(s)
```

Use `# @layout-site name` immediately before important PTO DSL statements for
stable named source anchors. Editable Python is AST-validated to a restricted
PTODSL subset before it is compiled by the server.

## Quick start

From the repo root ([pto_layout_explorer](https://github.com/peanutchan/pto_layout_explorer)):

```bash
# install tested wheel + deps — see ../../VERSIONS.md
cd layout_algebra/explorer
chmod +x run_server.sh
./run_server.sh
# → http://127.0.0.1:8765/  (override HOST/PORT/PYTHON_BIN/PTOAS_BIN as needed)
```

Default Python: `$REPO/.venv/bin/python`, else `PYTHON_BIN`, else a local
`venv-ptoas-vmi-0.1.3` if present. Tested wheel: **ptoas-vmi==0.1.3**.

## Phase 1.5 — evidence first

Intent MI sketch ≠ compiler VPTO ≠ CA metrics. A path is **proven** only when:

```text
Legal(P) ∧ compile_ok ∧ correctness_ok ∧ opsim metrics on disk
```

```bash
python3 cli.py proof --refresh
# → ../heatmaps/explorer_ca_proof.json + .md
python3 ../scripts/explorer_ca_proof.py          # same
```

UI: compare slots show **declared algebra**, **intent sketch**, **compiler VPTO**, and **CA** in separate panes. Cached wave-1 metrics attach automatically for mapped cells (checkbox re-runs opsim).

## Phase 3 — algebra → PTOAS

First-class `pto.vmi.layout_plan` is live (`--vmi-layout-mode=legacy|auto|override`).
See [`../algebra_ptoas_contract.md`](../algebra_ptoas_contract.md).

`Validate + PTOAS VPTO` and `Compare legacy vs auto` run:

```text
editable layout algebra / auto infer
  → pto.vmi.layout_plan (compiler-owned)
  → assigned VMI dump
  → full PTOAS --emit-vpto
  → final VPTO + algebra round-trip diagnostics
```

Exact-path CA (not wave-1 proxy):

```bash
python3 ../scripts/run_qvmi01_exact_ca.py
# → ../heatmaps/exact_ca/Q-VMI-01/report.json
```

Supported plan applications (inside PTOAS, not explorer regex):

- `MaterializeBoundary@vf + Expand(e2b)`: compact group store + grouped `vbrc`
  → broadcast `vload {preferred_expand="e2b"}`
- `Expand(vselr|vbrc)` / `KeepLive`: annotate grouped broadcast (no ST→LD rewrite)
- `StageSplit` / `MaterializeBoundary@stage`: cut `pto.vecscope` + expand reload
- `KeepLive` (MHC): hoist mix-acc ST/LD out of chunk `scf.for` into iter_arg
- `MaterializeBoundary@inner` (MHC): retain per-chunk spill; ensure `mem_bar`
- `Split(i_mhc,B)@outer`: KeepLive hoist then factor axis; `mem_bar` per outer tile
- `Expand(G=1,brc)`: current `BRC_B*` direct load

Rejected explicitly: `Expand(G>1,brc)` / `BRC_BLK`.

Still open: BRC_BLK token, pressure/MHC capacity model beyond soft `w_live`,
TIR front-end, joint L2/L3 solver with hard caps (override remains escape hatch).

## Auto layout inference (L1∩L2∩L3)

`Analyze` and `POST /api/auto_infer` enumerate Legal residency witnesses, score
them under TargetCaps (`w_membar·N_boundary`, expand pipe, extra VF, live tiles),
and pick the soft-cost champion. Soft policy (must match PTOAS `inferLayoutPlan`):

- Quant / group expand: KeepLive+vbrc ≪ Materialize@vf+e2b ≪ StageSplit+e2b
- MHC mix-acc: KeepLive ≪ Split(i_mhc,B)@outer ≪ Materialize@inner

UI: **Auto layout inference** table + **Seed algebra from champion**. Override
panel still wins when you hand-edit morphs / residency and compile.

APIs:

- `POST /api/auto_infer` — witnesses + champion + `layout_plan_text` (`source=auto`)
- `POST /api/analyze` also returns `auto_infer` and sets `cost_model_best_id` to the champion

## Online inference (VMI-only)

`Analyze` no longer fills the path table from hardcoded `patterns.json` cases.
Flow:

```text
pto.vmi DSL
  → detect layout facts (group reduce/store/vbrc, pack, …)
  → enumerate Legal / missing_lowering / proposed candidates from ISA rules
  → score + optional PTOAS compile per candidate
  → attach CA only when morph signature matches a wave-1 factory
```

APIs:

- `POST /api/analyze` (`infer_paths=true` by default; includes `auto_infer`)
- `POST /api/auto_infer` — residency witnesses + TargetCaps argmin
- `POST /api/enumerate` — candidates only
- `POST /api/compile_candidates` — PTOAS VPTO for all inferred paths

Gallery JSON remains CI fixtures / CA cell hints, not the live path enum.

## Algebra → VPTO regression (CI gate)

```bash
# from docs/ascend/layout_algebra
python3 scripts/test_algebra_vpto_regression.py
# optional: --pattern Q-VMI-01
# optional: --legal-only   # skip missing_lowering / proposed
# → heatmaps/algebra_vpto_regression.json + .md
```

Per demo template, the gate covers **gallery ∪ online enumerate ∪ auto_infer**
on both `templates/*.pto` and DSL→VMI (`templates_dsl/*.py` when present).
Each row is classified as `compile_ok` / `emit_ok` / `reject` / `skip`.
Uses VMI-detected `group=` (not catalog `G`) so Compact/Expand match the fixture.
StageSplit `compile_ok` requires assigned VMI with **≥2 `pto.vecscope`** + `mem_bar`
(not just an E2B token in VPTO). Exit non-zero on drift.

Golden apply surfaces: **Q-VMI-01** (KeepLive/Materialize/StageSplit expand) and
**TK-MHC-RED-01** (KeepLive / Materialize@inner). Other demos still enumerate Legal
morphs; fixtures without a rewriteable SSA pair are expected `reject`.

## CLI

```bash
python3 cli.py templates
python3 cli.py analyze --pattern Q-VMI-01
python3 cli.py validate --pattern Q-VMI-01 --path keeplive_vbrc
python3 cli.py lower --pattern Q-VMI-01 --path compact_st_brc
python3 cli.py ca --pattern Q-VMI-01 --path ptoas_current
python3 cli.py ca --pattern Q-VMI-01 --path keeplive_vbrc --opsim
python3 cli.py proof
python3 cli.py proof --refresh
```

## Default three-way slots

| Slot | Path | Meaning |
|------|------|---------|
| A | `ptoas_current` | As-is VMI → full ptoas (dump VPTO when `templates/<id>.pto` present) |
| B | `cost_model_best` | Min soft cost among legal catalog paths |
| C | champion | Template `default_compare` / measured win |

## Three editable/compiler stages

1. **Input pto.vmi module** — complete compilable benchmark module; edits
   automatically trigger fast `ptoas --emit-vpto`.
2. **Layout algebra IR** — editable morph sequence; checked against group,
   dtype, AcceptedLayouts, missing-lowering, and proposed-HW constraints.
3. **Layers** — compiler VPTO vs intent MI sketch (never conflated); CA is a
   separate job / cached proof column.

## API

- `POST /api/inference_lab` — Q-VMI-01 expand-site tree, or a generic per-pattern tree from the `.pto` fixture / auto_infer
- `GET /api/templates` — pto-vmi demos (31 families from `docs/demo_kernels.md`, DSL via `PTO_VMI_ROOT`) plus gallery fixtures (11) plus L0 locked IDs (57 after CAST×16)
- `GET /api/templates`
- `POST /api/analyze` (includes `ca_proof` per path + `ca_proven_path_ids`)
- `POST /api/validate`
- `POST /api/lower`
- `POST /api/emit_vpto` (fast synchronous PTOAS; no CA)
- `POST /api/compile_algebra` (validated algebra → concrete VMI → PTOAS VPTO)
- `POST /api/compile_ca` / `compile_ca_batch`
- `GET /api/ca_proof`
- `GET /api/jobs/{id}`
