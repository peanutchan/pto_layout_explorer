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
