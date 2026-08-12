# Layout algebra ↔ PTOAS contract (Phase 3+)

**Status:** first-class `pto.vmi.layout_plan` is live in PTOAS.
Explorer dual-path compile and Q-VMI-01 exact fatobj CA are wired.

## Goal

Validated layout algebra is a **compiler contract**, not a substitute for VPTO:

```text
layout.algebra  →  pto.vmi.layout_plan  →  apply  →  assigned VMI  →  VPTO  →  fatobj / opsim
                         ↑                                              ↓
                    override file / auto infer               round-trip morph check
```

## Modes (`ptoas --vmi-layout-mode`)

| Mode | Behavior |
|------|----------|
| `legacy` (default) | Historical pipeline unchanged (no plan passes) |
| `auto` | Infer plan from unified VMI, apply before unified→legacy |
| `override` | Require `--vmi-layout-plan-file` (or stamped override attr), validate+apply |

Artifacts:

- `--dump-vmi-layout-plan=<path>`
- `--dump-assigned-vmi=<path>`

## Layers (never conflate)

| Layer | Owner | Example |
|-------|--------|---------|
| Layout algebra IR | Explorer | `Compact(8) → Expand(8,e2b) → Pack(PK4)` |
| Layout plan | PTOAS module attr / file | `pto.vmi.layout_plan` |
| Intent MI sketch | Catalog `mi_ir` | 4-line sketch (not CA) |
| Compiler VPTO | `ptoas --emit-vpto` | Full legalized dump |
| Exact CA | fatobj + launch manifest | cycles / elem_per_cyc / correctness |

## Explorer

- `POST /api/compile_dual_path` — same VMI → legacy vs auto/override
- `POST /api/compile_algebra` — morphs → override plan file → PTOAS (no regex rewrite as truth)
- UI lanes: Original PTOAS · Layout-plan PTOAS · assigned VMI · plan text

## Exact-path CA (Q-VMI-01)

```bash
source $ASCEND_HOME_PATH/bin/setenv.bash
export PTOAS_BIN=.../build-llvm21/bin/ptoas PTOAS_ROOT=.../PTOAS-vmi
python3 scripts/run_qvmi01_exact_ca.py
```

Report: [`heatmaps/exact_ca/Q-VMI-01/report.json`](heatmaps/exact_ca/Q-VMI-01/report.json)

Measured (m=1×n=256 template, Ascend950PR_9599 opsim):

| Lane | Path fingerprint | cycles | correctness |
|------|------------------|--------|-------------|
| legacy | `vselr` | 161 | pass |
| auto | `E2B_B32` | 166 | pass |
| override_vselr | `vselr` | 161 | pass |

## Residency override (KeepLive / Split / Materialize@scope)

Authoritative escape hatch for §2.8 decisions in
[`background_layout_inference.md`](background_layout_inference.md):

| Plan keys | Morph form | Apply |
|-----------|------------|-------|
| `residency: keeplive` | `KeepLive` | Annotate expand; MHC hoist spill → iter_arg |
| `residency: materialize` + `materialize_scope` | `MaterializeBoundary@vf\|inner\|outer\|stage` | ST→LD / stage cut / inner spill |
| `residency: split` + `split_axis` + `split_factor` | `Split(i_mhc,B)@outer` | Factor loop + outer mem_bar |

Mutually exclusive. Override beats auto. Fail closed if IR cannot be rewritten.

## Lit

- `test/lit/vmi_new/vmi_layout_plan_infer_apply.pto`
- `test/lit/vmi_new/vmi_layout_plan_modes.pto`
- `test/lit/vmi_new/vmi_layout_plan_keeplive.pto`
- `test/lit/vmi_new/vmi_layout_plan_stagesplit.pto`
- `test/lit/vmi_new/vmi_layout_plan_mhc_keeplive.pto`
- `test/lit/vmi_new/vmi_layout_plan_mhc_inner.pto`
- `test/lit/vmi_new/vmi_layout_plan_mhc_split.pto`
- `test/lit/vmi_new/vmi_preferred_expand_hint.pto`

## Still open

1. Hard VRF-capacity / pressure model beyond soft `w_live` / `w_membar` scoring
2. BRC_BLK as a first-class preferred token (today `brc` → `BRC_B*`)
3. Generalize exact-CA manifests beyond Q-VMI-01
4. Production MHC `T.unroll(mhc)` rewrite (fixture uses runtime `scf.for`)

Auto soft-cost residency selection is live: explorer `auto_infer` and PTOAS
`inferLayoutPlan` agree on KeepLive+vbrc (quant) and KeepLive (MHC mix-acc).
Override still beats auto when a plan file / algebra morphs are supplied.
