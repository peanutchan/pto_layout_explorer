# AGENT_HANDOFF — Layout Explorer as a PTOAS rule lab

This file is for the **next session's agent**. Read it before touching the
Explorer UI or proposing PTOAS changes.

Last updated: 2026-08-22 23:45 HKT (Lok + brainstorm)

---

## Goal (Lok's words)

Today's Explorer is **not an explorer**. It only shows a case and the IR
PTOAS already produced. Materialize / vselr vs vdup lists every schedule,
including meaningless ones, and does not pin the choice to an op site.
Lok cannot use it to **design new PTOAS rules and IRs**.

He wants a **decision-tree** view with a strong argument for why PTOAS
chose this inference. Agents refine inferences (especially shape effects).
They do **not** recompile PTOAS C++ rules.

## Three-way split (do not smash these)

1. **Decision tree (V1 / V2, Legal)** — discrete, inspectable. Why a
   mapping is even allowed. Layout algebra stays `Layout : Coord → Index`.
   KeepLive = absence of a rewrite, not a token. Do not let agents author
   `Compact → Expand → KeepLive` strings.
2. **Rooftop cost (theory)** — analytical cost on a Legal leaf: bandwidth,
   issue, live bytes, extra VF, UB traffic. Strong enough that a mismatch
   means the *model* is wrong, not that we invent a new ISA rule.
3. **Heuristic coefficients θ** — AI may fit these (`Cost = analytical ×
   exp(residual_θ(features))`). Never a Legal vote.

A CA miss is a **calibration task** or a **named PTOAS-branch bug**.
Never promote a CA win into `isa_op_catalog.yaml`.

## Starting fixture

`Q-VMI-01` (`templates/Q-VMI-01.*`, `manifests/Q-VMI-01.json`,
`manifests/Q-VMI-01_override_vselr.plan`).

Current override plan on disk:

```
preferred_expand: vselr
materialize_boundary: false
stage_split: false
morphs: Compact(8) -> Expand(8,vselr) -> KeepLive -> Pack(PK4)
```

That string is a **receipt**, not the discovery. PTOAS already committed
to vselr.

Teaching shape of the tree (adapt to real IR, do not dump morphs):

```
expand needed?
  → source kind (compact group vs scalar/splat)
  → consumer is vcgmax?
  → Legal leaves {vselr, vdup/vbrc, e2b}
```

- vselr: in-reg permute. Cost grows with live vector fatness.
- vdup/vbrc: broadcast. Only if source is scalar/splat. If source is
  already a compact group, listing it is noise.
- e2b / Materialize: only if you *cut* residency. If KeepLive is already
  true, Materialize is a **different rule**, not a peer of vselr.
- Each live leaf must pin to the VMI op. If you cannot click the op, the
  possibility does not exist.
- Second case later: `P-BRC-02` beside Q-VMI-01, same rules, maybe
  different winner. Inspiration is the **delta** (liveness, G, consumer),
  not 40 more schedules.

## What changed on pto-b10 (this session) and why

Checked in **current** local Explorer snapshot so the next agent has a
baseline. These were already dirty on `main` before the redesign:

| File | Why |
|------|-----|
| `server/auth.py` (new) | HTTP Basic Auth from env. No password in git. |
| `server/app.py` | Mounts `BasicAuthMiddleware`; `/api/health` reports auth status. |
| `index.html` | `fetch` sends credentials; 401 tells you to sign in. |
| `run_server.sh` | Loads `.env` / `.explorer_auth`; generates a local password file if missing. |
| `.gitignore` | Ignores `.env` and `.explorer_auth`. |
| `AGENT_HANDOFF.md` (this file) | Next-session brief: goal, split, stubs, rules. |

**Do not commit** `.env`, `.explorer_auth`, or any password.

A Cursor cloud agent was launched on
`https://github.com/peanutchan/pto_layout_explorer` (from origin/main,
commit `b462c94`) to implement the Q-VMI-01 decision-tree + rooftop
first slice and open a PR. Agent id:
`bc-ffc9fc82-10c2-4db0-8ab0-855312cecdd0`.

**Reconcile:** pto-b10 `main` has the auth snapshot above; GitHub
`origin/main` at launch did **not**. The PR may miss auth. Merge
carefully. Do not let the PR drop auth or commit secrets.

## What is still stubbed / not done

- Decision-tree UI on Q-VMI-01 (in flight on the cloud agent).
- Real rooftop numbers from `scripts/cost_model.py` /
  `vpto_cost_features.py` (stubs OK labeled STUB).
- Residual vs Exact CA.
- Second case `P-BRC-02`.
- `rule_proposal.v1` API / spidering cases from other repos.
- Any PTOAS C++ change. **Out of scope** until a named branch is
  agreed.

## How to run

On pto-b10:

```bash
cd /home/happybot/projects/pto_layout_explorer
# venv + ptoas-vmi wheel: see README.md / VERSIONS.md
export PYTHON_BIN=$PWD/.venv/bin/python   # if present
./layout_algebra/explorer/run_server.sh
# → http://127.0.0.1:8765/  or  http://pto-b10.ddns.net:8765/
```

Auth is env-only. Password lives in `.explorer_auth` (gitignored).

## Rules for the next agent

- Do not let agents author CuTe morph strings.
- Do not silently edit `isa_op_catalog.yaml`.
- Do not rewrite `VMILayoutAssignment.cpp` because CA liked a leaf.
- Do not enumerate every auto-infer schedule.
- Decision tree first, rooftop second, θ last.
- If you change a file, **append a row to the table above** with why.

## Next concrete steps

1. Land the Q-VMI-01 tree + rooftop (cloud PR or local follow-up).
2. Wire rooftop terms from the existing cost scripts; label leftovers STUB.
3. Put `P-BRC-02` next to Q-VMI-01 (same rules, different winner).
4. Only then: `rule_proposal.v1` + human merge + corpus gate
   (E1–E3 + identity cells).

---

## 2026-08-22 UTC — Q-VMI-01 tree + rooftop first slice (cloud agent)

Rebased onto `25edd06`. **Auth is kept.** `.env` / `.explorer_auth` are
not in this commit. Lok's brief above is unchanged; this section only
records the tree/rooftop files.

Opening the explorer still defaults to **Q-VMI-01** (first gallery row).
The Legal tree + rooftop card is the first screen object, above the
4-column morph dump.

| File | Why |
|------|-----|
| `server/inference_lab.py` (new) | Builds the Q-VMI-01 expand-site Legal tree from VMI facts + the override pick. Attaches STUB rooftop from `cost_model` / TargetCaps. Does not enumerate auto-infer schedules. |
| `server/pipeline.py` | `analyze()` returns `inference_lab` so opening Q-VMI-01 one-clicks the lab. |
| `server/app.py` | Adds `POST /api/inference_lab`. Still imports `auth` and mounts `BasicAuthMiddleware`. `/api/health` still reports auth status. |
| `index.html` | Primary object is the tree + rooftop + residual. Old auto-infer / morph tables labeled secondary. Click a leaf site to jump to the VMI line. `fetch` still sends credentials and surfaces 401. |
| `server/test_inference_lab.py` (new) | Locks the Q-VMI-01 argument: Legal `{vselr, vdup}`, e2b dead because KeepLive, splat vdup dead, pick = override `vselr`, rooftop+residual labeled STUB, expand pinned to `%scale_vec = pto.vmi.vbrc`. |
| `README.md` (explorer + repo root) | Pointer so humans find this handoff. |

Honest IR adaptation (do not “fix” back to a fake yes):

- Expand **consumer** on Q-VMI-01 is `vdiv` (scale apply), not `vcgmax`.
- Compact **producer** is `vcmax` → VPTO `vcgmax`. That is enough to
  open `{vselr, vdup}` on the KeepLive site.
- Lok's teaching note that grouped-source vdup is noise is the **R1
  splat** leaf (`splat_vdup`, dead). Grouped broadcast (`vdup` /
  `vbrc`) stays a Legal peer of `vselr` on this site; rooftop (B)
  decides, not a new lemma.

Still stubbed after this slice: rooftop totals, fatness / wide-expand
adjust, residual (`CA − rooftop` is `null`). `vpto_cost_features` is
not in this repo. Exact CA is not attached here.

```bash
cd layout_algebra/explorer
./run_server.sh
python3 -m unittest server.test_inference_lab -v
```

Do not drop auth. Do not commit secrets. Do not edit PTOAS C++ or
promote CA wins into V2.

---

## 2026-08-23 UTC — restore gallery demos + inference without DSL

Two user-facing Explorer bugs after the Q-VMI-01 inference-lab slice:

1. **“31 demo benchmark gone”** — searched this repo (gallery `patterns.json`,
   `templates/*.pto`, L0 `verification_matrix.json` / `proof_worksheets.md`,
   `gen_l0_worksheets.py`, heatmaps / `algebra_vpto_regression`, explorer git
   history, AGENT_HANDOFF “E1–E3 + identity cells”, DEMO- / identity naming).
   **There is no 31-row demo list here.** Closest *counts* (not a picker list):
   L0 locked **57** (CAST expanded) / **41** named IDs; P-locked **28**;
   constructed 28+Q-VMI-01/02/03 = 31. None of those extra IDs have a `.pto`
   fixture. The largest **analyzable** identity/demo corpus is the **11**
   gallery fixtures (`patterns.json` ∩ `templates/*.pto`). Restored that set
   in the picker (optgroup + corpus_count). Did **not** invent 20 extra rows.

2. **Inference died when switching templates** — `build_inference_lab` returned
   `supported: false` for every non-Q-VMI-01 id (“First slice is Q-VMI-01
   only”). `compileDsl` on an empty textarea said “no PTO DSL template”
   (only Q-VMI-01 has `templates_dsl/*.py`). Analyze now loads VMI from the
   `.pto` fixture when DSL is absent; switching clears `vmi.generated` /
   `dsl.touched` and cancels the DSL debounce. Generic `inference_lab` is a
   real per-pattern tree from VMI facts + auto_infer / expand site. The
   Q-VMI-01 vselr/vdup expand-site tree is **kept**, not replaced.

| File | Why |
|------|-----|
| `server/inference_lab.py` | Dispatch: Q-VMI-01 specialized lab unchanged; other ids get a generic supported tree (auto_infer witnesses / identity), never the “Q-VMI-01 only” stub. |
| `server/pipeline.py` | Blank `vmi_source` falls back to `templates/<id>.pto`. `analyze()` passes `auto_infer` into the lab and returns `has_dsl`. |
| `server/app.py` | `/api/templates` reports `corpus=gallery` + real `corpus_count` (11). |
| `index.html` | Picker lists all 11 fixtures; no-DSL path skips compileDsl; template switch resets generated VMI / dsl.touched; lab UI no longer tells you to switch back to Q-VMI-01. |
| `server/test_inference_lab.py` | Other-fixture case is now a generic supported lab. |
| `server/test_demo_corpus.py` (new) | Locks 11-fixture picker, no-DSL analyze + lab, switch-away-from-Q-VMI-01. |

```bash
cd layout_algebra/explorer
python3 -m unittest server.test_inference_lab server.test_demo_corpus -v
```

### Follow-up (same day): L0 locked IDs *are* the “31 demo” catalog

Lok’s “31 demo” is the L0 locked set in `verification_matrix.json` (not a
missing 31-file). `gen_l0_worksheets.expand_ids` expands `Q-CI-CAST-*x16` to
**57** IDs. Gallery `patterns.json` only kept 11 of those (plus extra
`TK-MHC-RED-01`). The picker now lists **gallery fixtures + every L0 ID**.
IDs without `templates/*.pto` stay selectable: analyze returns a
`fixture_missing` lab (page does not break). No invented IDs.

| File | Why |
|------|-----|
| `server/l0_corpus.py` (new) | Same CAST expansion as `gen_l0_worksheets.py`. |
| `server/pipeline.py` | `get_pattern` / `list_templates` include L0 stubs. |
| `server/inference_lab.py` | Empty VMI + L0 id → supported `l0_locked` tree. |
| `index.html` | Second optgroup: L0 locked, no fixture. |

### 2026-08-23 UTC — restore tiled Q-VMI-01 PTO DSL

GitHub still had the short Aug 12 single-tile 256-elem kernel. Replaced
`templates_dsl/Q-VMI-01.py` with the Aug 22 tiled E/BLOCK kernel Lok was
using (tilelang-deepseek explorer / live pto-b10). Verbatim check-in so
the next checkout does not drop it. No host file was on disk here, so
`Q-VMI-01_host.py` was not added. No PTOAS C++ / `isa_op_catalog.yaml`
edits. Auth unchanged.

| File | Why |
|------|-----|
| `templates_dsl/Q-VMI-01.py` | Tiled E/BLOCK kernel (`VL=256`, `G=8`, masks inside the VL loop). |

### 2026-08-24 UTC — pto-vmi 31 demo families are the real “31 demo”

Correction: Lok’s “31 demo” is **not** `L0_locked_ids`. It is the pto-vmi
kernel list in `docs/demo_kernels.md` (heading “demo kenrels(30)”, 31
family names). Each family has real PTO DSL under
`PTO_VMI_ROOT/dsl/<Family>/` (default `/home/happybot/projects/pto-vmi`).
This repo does **not** vendor the 31 sources. Optional override remains
`templates_dsl/<Family>.py`.

Picker first optgroup: `pto-vmi demos (N)` with `has_dsl` when the .py
exists. Selecting `RowMaxKernel` (or any of the 31) loads that DSL and
compiles like Q-VMI-01. Empty VMI + DSL does **not** go through
`_missing_fixture_lab`. Q-VMI-01 specialized tree is unchanged. Q-CI-PT-02
is TileLang SimtVF and is **not** given a fake `.py`.

| File | Why |
|------|-----|
| `server/pto_vmi_demos.py` (new) | Exact 31 families + verified picks; resolve from `PTO_VMI_ROOT`. |
| `server/pipeline.py` | `get_pattern` / `list_templates` / inject accept demo family ids. |
| `server/inference_lab.py` | Demo + empty VMI → `dsl_pending` generic lab, not fixture_missing. |
| `index.html` | First optgroup is pto-vmi demos. |
| `run_server.sh` | Default `PTO_VMI_ROOT` when the pto-b10 tree exists. |

---

## 2026-08-24 HKT — Corpus / Groups page (live demo_kernels.md 31)

Corpus grouping page: seeded tags from pick DSLs for the **live**
`docs/demo_kernels.md` 31, plus 8 gallery extras that are not already
the 31. Catalog-mapped leftovers from the imported list: **8** (the old
9 minus `FlatQuantExpMaxDintlvB16VfKernel` / P-QUANT-01). The other 17
tagged rows have empty rules. Two live-swap families already have
catalog overlaps only (still `pattern_class=null`):
`DynamicBlockMxQuantGatherVfKernel` ← P-GATH-01, R7;
`QuantMaxVfKernel` ← P-QUANT-03, R2,R5,R6.

`group_bcast` is empty on the 31; it lives in gallery Q-VMI-01 / Q-VMI-03
+ P-BRC-02. `dintlv` primary is also empty on the 31 (gallery P-INT-01).

This page follows the **live** `demo_kernels.md` 31, not the earlier
imported list. Dropped: ActMinMaxClamp, DynamicMxQuantVfKernel,
ScaleVfKernel, ScalarAxpyKernel, VFProcessSwigluVfQuantKernel,
FlatQuantExpMaxDintlvB16VfKernel. Added: confusionSoftmaxGradArKernel,
DynamicBlockMxQuantGatherVfKernel, MergeModeKernel,
GeluDynamicQuantWorkspaceKernel, VFProcessSwigluVfKernel,
QuantMaxVfKernel.

The new six stay `pattern_class=null` / `algebra_rules=[]` (except the
two catalog overlaps above) / `legal_site=pending` / `pick_file` null
until verified pick-DSL tags arrive. Do not invent the rest.

Tag overrides are UI-only (`localStorage` key `explorer.corpus_tags`).
Do not grow Legal from a retag. Do not write overrides into C++ or the
catalog. Agents later may only comment via `rule_proposal.v1` (not this
slice). Q-CI-PT-02 is still skipped. Auth unchanged; no secrets.

| File | Why |
|------|-----|
| `corpus_tags.json` | Seeded tag table: live 31 + 8 gallery extras. |
| `server/corpus_tags.py` | Load / group the seed. |
| `server/app.py` | `GET /api/corpus` + static `/corpus_tags.json`. Auth middleware kept. |
| `index.html` | First-class Corpus / Groups view; click opens the existing picker / lab. |
| `server/pto_vmi_demos.py` | Picker list is the live 31 (6 swapped). No invented picks for the new six. |
| `server/test_demo_corpus.py` | Locks the live family set. |
| `server/test_corpus_tags.py` | Locks 31 + 8, empty group_bcast/dintlv on the 31, no Q-CI-PT-02, pending six. |

```bash
cd layout_algebra/explorer
python3 -m unittest server.test_corpus_tags server.test_demo_corpus -v
```

### Follow-up (same day): verified tags for the live-swap six

Picker + seed now use the exact live `demo_kernels.md` order. The six
swap-ins are tagged from pick DSLs (not invented):

| Family | pattern_class | pick | rules / L0 |
|--------|---------------|------|------------|
| confusionSoftmaxGradArKernel | group_reduce | case0_fp32_fp32_64_128 | — |
| DynamicBlockMxQuantGatherVfKernel | group_reduce | case0_fp16_u8_2 | R7 / P-GATH-01 |
| MergeModeKernel | elementwise | case0_fp32_fp32_32_1020 | — |
| GeluDynamicQuantWorkspaceKernel | group_reduce | case0_fp32_fp32_32_64 | — |
| VFProcessSwigluVfKernel | swiglu | case0_fp16_fp16_128_64 | — |
| QuantMaxVfKernel | quant_dequant | case0_fp32_fp8_2048 | R2,R5,R6 / P-QUANT-03 |

Live-31 group counts: group_reduce 6, group_bcast 0, cvt_256 1,
pack_width 2, nz_store 4, dintlv 0, hist 2, swiglu 3, elementwise 8,
quant_dequant 5. Catalog-mapped families: **10**.

Tag overrides remain UI-only. Do not grow Legal from a retag.

confusionSoftmaxGradArKernel `note`: classification was read from case1;
do not invent case0 shapes. Keep `pick_file` as VERIFIED_PICKS case0.

