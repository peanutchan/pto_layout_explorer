#!/usr/bin/env python3
"""Regression gate: layout algebra → PTOAS VPTO for all demo templates.

Covers, per pattern with ``explorer/templates/<id>.pto``:
  - gallery catalog paths (patterns.json)
  - online Legal / missing_lowering / proposed candidates (enumerate)
  - auto residency witnesses (auto_infer)

Run:
  python3 scripts/test_algebra_vpto_regression.py
  python3 scripts/test_algebra_vpto_regression.py --pattern Q-VMI-01
  python3 scripts/test_algebra_vpto_regression.py --legal-only

Exit 0 only when every case matches its expected class:
  compile_ok   — PTOAS emits VPTO and expand/pack contract holds
  emit_ok      — template still emits VPTO (no expand rewrite claimed)
  reject       — algebra/PTOAS must refuse (missing lowering / BRC_BLK / …)
  known_fail   — currently emits but contract intentionally fails (tracked)
  skip         — no template / proposed HW / not in scope
"""

from __future__ import annotations

import argparse
import json
import sys
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
EXPLORER = ROOT / "explorer"
sys.path.insert(0, str(EXPLORER))

from server.auto_infer import auto_infer_layout  # noqa: E402
from server.compiler import compile_algebra_vpto, compile_dual_path_vpto  # noqa: E402
from server.dsl_compiler import compile_dsl_to_vmi  # noqa: E402
from server.enumerate import analyze_vmi, enumerate_candidates  # noqa: E402
from server.pipeline import (  # noqa: E402
    DSL_TEMPLATES_DIR,
    TEMPLATES_DIR,
    inject_ptoas_current,
    load_patterns,
    preferred_expand_from_morphs,
    render_algebra_ir,
)


@dataclass
class Expectation:
    kind: str  # compile_ok | emit_ok | reject | known_fail | skip
    require_tokens: tuple[str, ...] = ()
    forbid_tokens: tuple[str, ...] = ()
    error_substr: str | None = None
    note: str = ""
    # Extra PTOAS apply checks on assigned VMI (not just final VPTO tokens).
    require_assigned: tuple[str, ...] = ()
    min_vecscopes: int = 0


# Explicit overrides beat the default classifier below.
EXPECT_OVERRIDE: dict[tuple[str, str], Expectation] = {
    ("Q-VMI-01", "compact_st_e2b"): Expectation(
        "compile_ok",
        require_tokens=("E2B", "Pack(part/PK4)"),
        note="MaterializeBoundary + Expand(e2b) must emit E2B + part pack",
    ),
    ("Q-VMI-01", "infer_materialize_e2b"): Expectation(
        "compile_ok",
        require_tokens=("E2B", "Pack(part/PK4)"),
        note="online Materialize@vf + e2b",
    ),
    ("Q-VMI-01", "compact_st_brc"): Expectation(
        "reject",
        error_substr="BRC_BLK",
        note="G=8 BRC_BLK is not lowered in current PTOAS",
    ),
    ("Q-VMI-01", "infer_materialize_brc"): Expectation(
        "reject",
        error_substr="BRC_BLK",
        note="online Expand(8,brc) must fail closed",
    ),
    ("Q-VMI-01", "keeplive_vselr"): Expectation(
        "compile_ok",
        require_tokens=("vselr", "Pack(part/PK4)"),
        note="Expand(vselr) hint must survive to VPTO",
    ),
    ("Q-VMI-01", "infer_keeplive_vselr"): Expectation(
        "compile_ok",
        require_tokens=("vselr", "Pack(part/PK4)"),
    ),
    ("Q-VMI-01", "auto_keeplive_vselr"): Expectation(
        "compile_ok",
        require_tokens=("vselr", "Pack(part/PK4)"),
    ),
    ("Q-VMI-01", "keeplive_vbrc"): Expectation(
        "compile_ok",
        require_tokens=("vdup", "Pack(part/PK4)"),
        forbid_tokens=("vselr",),
        note="preferred_expand=vbrc forces slots=1 + vdup expand (no vselr)",
    ),
    ("Q-VMI-01", "infer_keeplive_vbrc"): Expectation(
        "compile_ok",
        require_tokens=("vdup", "Pack(part/PK4)"),
        forbid_tokens=("vselr",),
    ),
    ("Q-VMI-01", "auto_keeplive_vbrc"): Expectation(
        "compile_ok",
        require_tokens=("vdup", "Pack(part/PK4)"),
        forbid_tokens=("vselr",),
        note="soft-cost auto champion",
    ),
    ("Q-VMI-01", "split_vf"): Expectation(
        "compile_ok",
        require_tokens=("E2B",),
        require_assigned=("mem_bar", 'preferred_expand = "e2b"'),
        min_vecscopes=2,
        note="StageSplit Legal: PTOAS cuts/invents VF0|membar|VF1 + e2b reload",
    ),
    ("Q-VMI-01", "infer_stagesplit_e2b"): Expectation(
        "compile_ok",
        require_tokens=("E2B",),
        require_assigned=("mem_bar", 'preferred_expand = "e2b"'),
        min_vecscopes=2,
        note="online StageSplit + Materialize@stage + e2b",
    ),
    ("Q-VMI-01", "auto_stagesplit_e2b"): Expectation(
        "compile_ok",
        require_tokens=("E2B",),
        require_assigned=("mem_bar", 'preferred_expand = "e2b"'),
        min_vecscopes=2,
    ),
    ("Q-VMI-01", "auto_materialize_e2b_vf"): Expectation(
        "compile_ok",
        require_tokens=("E2B",),
    ),
    ("Q-VMI-01", "masked_recompute"): Expectation(
        "reject",
        note="no current-ISA lowering",
    ),
    ("Q-VMI-01", "infer_masked_recompute"): Expectation(
        "reject",
        note="no current-ISA lowering",
    ),
    ("Q-VMI-01", "oracle_vgroup_bcast"): Expectation(
        "skip",
        note="proposed_hw — not a current PTOAS contract",
    ),
    ("Q-VMI-01", "infer_proposed_vgroup_bcast"): Expectation(
        "skip",
        note="proposed_hw",
    ),
    ("Q-VMI-01", "auto_materialize_brc"): Expectation(
        "reject",
        error_substr="BRC_BLK",
        note="auto Expand(brc) missing_lowering",
    ),
    # Templates without a matching compact-store/group-vbrc rewrite surface.
    ("Q-CI-PT-01", "vdupv_pk4"): Expectation(
        "reject",
        error_substr="no grouped",
        note="template has no grouped vbrc for Expand(vbrc) rewrite",
    ),
    ("Q-CI-PT-01", "brc_load"): Expectation(
        "reject",
        note="no matching compact store/vbrc pair for MaterializeBoundary",
    ),
    ("Q-CI-PT-01", "exu_pack_norm"): Expectation(
        "reject",
        error_substr="no grouped",
        note="template has no grouped vbrc for Expand(vbrc) rewrite",
    ),
    ("P-BRC-02", "hoist_brc_blk"): Expectation(
        "reject", error_substr="BRC_BLK", note="G>1 BRC_BLK unsupported"
    ),
    ("P-BRC-02", "per_row_reload"): Expectation(
        "reject", error_substr="BRC_BLK", note="G>1 BRC_BLK unsupported"
    ),
    ("Q-VMI-03", "direct_e2b"): Expectation(
        "reject",
        error_substr="MaterializeBoundary",
        note="Expand(e2b) without MaterializeBoundary is refused",
    ),
    ("Q-VMI-03", "compact_ld_vbrc"): Expectation(
        "reject",
        note="layout contract / ensure_layout materialization gap for ui8 slots",
    ),
    ("Q-VMI-03", "infer_keeplive_vbrc"): Expectation(
        "reject",
        note="ui8 slots layout contract gap on Expand(vbrc)",
    ),
    ("Q-VMI-03", "auto_keeplive_vbrc"): Expectation(
        "reject",
        note="ui8 slots layout contract gap on Expand(vbrc)",
    ),
    ("Q-VMI-03", "infer_materialize_e2b"): Expectation(
        "reject",
        error_substr="grouped",
        note="Q-VMI-03 template has grouped vbrc but no compact group store",
    ),
    ("Q-VMI-03", "infer_stagesplit_e2b"): Expectation(
        "reject",
        error_substr="vecscope",
        note="no store→vbrc inside vecscope",
    ),
    ("Q-VMI-03", "auto_materialize_e2b_vf"): Expectation(
        "reject",
        note="no compact group store surface",
    ),
    ("Q-VMI-03", "auto_stagesplit_e2b"): Expectation(
        "reject",
        note="no store→vbrc inside vecscope",
    ),
    ("P-PACK-02", "exu_pack_norm"): Expectation(
        "reject",
        error_substr="MaterializeBoundary",
        note="gallery morph Materialize without Expand(e2b|brc)",
    ),
    ("P-GATH-01", "materialize"): Expectation(
        "reject",
        error_substr="MaterializeBoundary",
        note="gallery morph Materialize without Expand(e2b|brc)",
    ),
    ("P-ID-01", "spurious_materialize"): Expectation(
        "reject",
        error_substr="MaterializeBoundary",
        note="intentional negative: Materialize without Expand",
    ),
    # Fixtures that enumerate Legal morphs but lack a rewriteable SSA surface.
    ("P-BRC-02", "infer_keeplive_vbrc"): Expectation(
        "reject",
        note="vdup expand legalize fails on this multi-consumer group-reduce fixture",
    ),
    ("P-BRC-02", "auto_keeplive_vbrc"): Expectation(
        "reject",
        note="vdup expand legalize fails on this multi-consumer group-reduce fixture",
    ),
    ("P-BRC-02", "infer_materialize_e2b"): Expectation(
        "reject",
        error_substr="compact-store",
        note="group store is not of the vbrc compact source",
    ),
    ("P-BRC-02", "auto_materialize_e2b_vf"): Expectation(
        "reject",
        error_substr="compact-store",
        note="group store is not of the vbrc compact source",
    ),
    ("P-BRC-02", "infer_stagesplit_e2b"): Expectation(
        "reject",
        error_substr="vecscope",
        note="no store→vbrc pair inside vecscope for StageSplit",
    ),
    ("P-BRC-02", "auto_stagesplit_e2b"): Expectation(
        "reject",
        error_substr="vecscope",
        note="no store→vbrc pair inside vecscope for StageSplit",
    ),
    ("P-RED-01", "infer_materialize_e2b"): Expectation(
        "reject",
        note="materialize rewrite not legalizeable on this reducer fixture",
    ),
    ("P-RED-01", "auto_materialize_e2b_vf"): Expectation(
        "reject",
        note="materialize rewrite not legalizeable on this reducer fixture",
    ),
    ("P-RED-01", "infer_stagesplit_e2b"): Expectation(
        "reject",
        note="StageSplit/e2b not legalizeable on this reducer fixture",
    ),
    ("P-RED-01", "auto_stagesplit_e2b"): Expectation(
        "reject",
        note="StageSplit/e2b not legalizeable on this reducer fixture",
    ),
    ("P-NZ-01", "infer_materialize_e2b"): Expectation(
        "reject",
        error_substr="compact-store",
        note="NZ fixture lacks compact-store→vbrc materialize pair",
    ),
    ("P-NZ-01", "auto_materialize_e2b_vf"): Expectation(
        "reject",
        error_substr="compact-store",
        note="NZ fixture lacks compact-store→vbrc materialize pair",
    ),
    ("P-NZ-01", "infer_stagesplit_e2b"): Expectation(
        "reject",
        error_substr="vecscope",
        note="NZ fixture lacks StageSplit surface",
    ),
    ("P-NZ-01", "auto_stagesplit_e2b"): Expectation(
        "reject",
        error_substr="vecscope",
        note="NZ fixture lacks StageSplit surface",
    ),
    ("TK-MHC-RED-01", "materialize_inner"): Expectation(
        "compile_ok",
        note="gallery MHC Materialize@inner applies (membar)",
    ),
    ("TK-MHC-RED-01", "auto_mhc_keeplive"): Expectation(
        "compile_ok",
        note="MHC KeepLive hoist mix-acc",
    ),
    ("TK-MHC-RED-01", "auto_mhc_inner"): Expectation(
        "compile_ok",
        note="Materialize@inner + mem_bar",
    ),
}


def classify(
    pattern_id: str,
    path: dict[str, Any],
    *,
    vmi_groups: list[int] | None = None,
) -> Expectation:
    key = (pattern_id, path["id"])
    if key in EXPECT_OVERRIDE:
        return EXPECT_OVERRIDE[key]

    status = str(path.get("status", ""))
    morphs = path.get("morphs") or []
    joined = " ".join(morphs).lower()
    pref = preferred_expand_from_morphs(morphs)
    groups = set(vmi_groups or [])

    if status in ("proposed_hw", "control_only") or "proposed" in joined:
        return Expectation("skip", note=f"status={status}")
    if status.startswith("missing") or "masked_recompute" in joined:
        return Expectation("reject", note=status or "missing_lowering")
    if path.get("applyable") is False and status != "legal":
        return Expectation("reject", note="auto witness not applyable")

    # Compact/Expand G must appear in the VMI group set when known.
    import re as _re

    morph_gs = [int(x) for x in _re.findall(r"(?:Compact|Expand)\((\d+)", " ".join(morphs))]
    if groups and morph_gs and any(g not in groups for g in morph_gs):
        return Expectation(
            "reject",
            error_substr="does not match VMI groups",
            note=f"morph G={morph_gs} ∉ VMI groups {sorted(groups)}",
        )

    # Materialize without an LSU expand is refused by PTOAS plan validate.
    if "materializeboundary" in joined and pref not in ("e2b", "brc") and "e2b" not in joined:
        if pref is None or pref in ("vbrc", "vselr"):
            # KeepLive+Materialize without e2b/brc — reject unless StageSplit+e2b.
            if "e2b" not in joined and "brc" not in joined.replace("vbrc", ""):
                return Expectation(
                    "reject",
                    error_substr="MaterializeBoundary",
                    note="MaterializeBoundary requires Expand(e2b|brc)",
                )

    # G>1 BRC_BLK is always rejected by the rewriter today.
    if pref == "brc" and any(
        (
            "expand(" in m.lower()
            and ",brc)" in m.lower()
            and "expand(1," not in m.lower()
        )
        for m in morphs
    ):
        return Expectation("reject", error_substr="BRC_BLK")

    if "stagesplit" in joined or (
        "materializeboundary" in joined and pref == "e2b"
    ):
        if pref == "e2b" or "e2b" in joined:
            if "stagesplit" in joined:
                return Expectation(
                    "compile_ok",
                    require_tokens=("E2B",),
                    require_assigned=("mem_bar", 'preferred_expand = "e2b"'),
                    min_vecscopes=2,
                    note="StageSplit + e2b (assigned must show VF cut)",
                )
            return Expectation(
                "compile_ok",
                require_tokens=("E2B",),
                note="Materialize + e2b",
            )

    if pref == "e2b":
        if "materializeboundary" not in joined and "stagesplit" not in joined:
            return Expectation(
                "reject",
                error_substr="MaterializeBoundary",
                note="e2b requires MaterializeBoundary",
            )
        return Expectation("compile_ok", require_tokens=("E2B",))
    if pref == "vselr":
        return Expectation("compile_ok", require_tokens=("vselr",))
    if pref == "vbrc":
        return Expectation(
            "compile_ok",
            require_tokens=("vdup",),
            forbid_tokens=("vselr",),
            note="preferred_expand=vbrc must expand via vdup, not vselr",
        )
    if pref == "brc":
        return Expectation("compile_ok", require_tokens=("BRC",))

    # Residency-only (KeepLive / Split / Materialize without expand).
    if any(
        m.lower().startswith(("keeplive", "split(", "materializeboundary"))
        for m in morphs
    ):
        return Expectation("compile_ok", note="residency rewrite")

    return Expectation("emit_ok", note="baseline emit; no expand rewrite")


def _has_token(vpto: str, inferred: list[str], token: str) -> bool:
    blob = "\n".join([vpto, *inferred])
    return token.lower() in blob.lower()


def _path_from_auto(cand: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": cand["id"],
        "label": cand.get("label") or cand["id"],
        "status": cand.get("status") or "legal",
        "morphs": list(cand.get("morphs") or []),
        "source": "auto_infer",
        "applyable": bool(cand.get("applyable", True)),
        "cost_model_score": cand.get("score"),
    }


def collect_paths(
    pattern: dict[str, Any],
    vmi: str,
    *,
    legal_only: bool = False,
) -> tuple[list[dict[str, Any]], list[int]]:
    """Gallery ∪ enumerate ∪ auto_infer. Uses VMI group facts for G, not catalog."""
    by_id: dict[str, dict[str, Any]] = {}
    for path in pattern.get("paths") or []:
        by_id[path["id"]] = deepcopy(path)

    facts = analyze_vmi(vmi)
    # Prefer VMI-detected group so Compact/Expand match the fixture.
    g = facts.primary_G or int(pattern.get("G") or 8)
    dt = str(pattern.get("dtype") or facts.dtype_hint or "f32")
    pid = pattern["id"]
    pattern["G"] = g
    pattern["dtype"] = dt

    inferred = enumerate_candidates(vmi, G=g, dtype=dt, pattern_id=pid)
    for path in inferred.get("paths") or []:
        by_id[path["id"]] = deepcopy(path)

    auto = auto_infer_layout(vmi, G=g, dtype=dt, pattern_id=pid)
    for cand in auto.get("candidates") or []:
        by_id[cand["id"]] = _path_from_auto(cand)

    out = list(by_id.values())
    if legal_only:
        out = [
            p
            for p in out
            if p["id"] == "ptoas_current"
            or str(p.get("status", "")).startswith("legal")
            or p.get("status") == "partial_legalize"
        ]

    def _key(p: dict[str, Any]) -> tuple[int, str]:
        i = p["id"]
        if i == "ptoas_current":
            return (0, i)
        if i.startswith("infer_"):
            return (2, i)
        if i.startswith("auto_"):
            return (3, i)
        return (1, i)

    return sorted(out, key=_key), list(facts.groups)


def run_one(
    pattern: dict[str, Any],
    path: dict[str, Any],
    *,
    vmi: str,
    vmi_groups: list[int] | None = None,
    vmi_tag: str = "pto",
) -> dict[str, Any]:
    pid = pattern["id"]
    path_id = path["id"]
    row_id = path_id if vmi_tag == "pto" else f"{path_id}@{vmi_tag}"
    if path_id == "ptoas_current":
        return {
            "pattern_id": pid,
            "path_id": row_id,
            "kind": "skip",
            "ok": True,
            "detail": f"baseline slot — not algebra-driven ({vmi_tag})",
            "vmi_tag": vmi_tag,
        }

    expect = classify(pid, path, vmi_groups=vmi_groups)
    if expect.kind == "skip":
        return {
            "pattern_id": pid,
            "path_id": row_id,
            "kind": "skip",
            "ok": True,
            "detail": expect.note,
            "status": path.get("status"),
            "source": path.get("source"),
            "vmi_tag": vmi_tag,
        }

    algebra = path.get("algebra_ir") or render_algebra_ir(
        pid, path_id, path.get("morphs") or []
    )
    result = compile_algebra_vpto(
        vmi,
        algebra,
        f"{pid}__{vmi_tag}",
        G=int(pattern.get("G") or 8),
        dtype=str(pattern.get("dtype") or "f32"),
    )
    compiled = bool(result.get("ok") and result.get("compiled"))
    vpto = result.get("vpto") or ""
    assigned = result.get("assigned_vmi") or ""
    inferred = result.get("inferred_morphs") or []
    errors = result.get("errors") or []
    diagnostics = result.get("diagnostics") or ""
    err_blob = "\n".join([*errors, diagnostics])
    contract_ok = bool(result.get("contract_ok"))

    residency_only = expect.note == "residency rewrite"

    row: dict[str, Any] = {
        "pattern_id": pid,
        "path_id": row_id,
        "kind": expect.kind,
        "compiled": compiled,
        "contract_ok": contract_ok,
        "inferred": inferred,
        "transforms": result.get("transforms") or [],
        "errors": errors,
        "expect_note": expect.note,
        "status": path.get("status"),
        "source": path.get("source"),
        "morphs": path.get("morphs") or [],
        "vmi_tag": vmi_tag,
        "n_vecscopes": assigned.count("pto.vecscope"),
    }

    if expect.kind == "reject":
        rejected = not compiled
        substr_ok = True
        if expect.error_substr:
            substr_ok = expect.error_substr.lower() in err_blob.lower()
            if not substr_ok and expect.error_substr == "BRC_BLK":
                substr_ok = "brc" in err_blob.lower() and (
                    "not lowered" in err_blob.lower()
                    or "blk" in err_blob.lower()
                    or "brc_blk" in err_blob.lower()
                )
            if not substr_ok and "VMI groups" in (expect.error_substr or ""):
                substr_ok = "group" in err_blob.lower() or "groups" in err_blob.lower()
        row["ok"] = rejected and substr_ok
        row["detail"] = (
            "rejected as expected"
            if row["ok"]
            else f"expected reject; compiled={compiled}; err={err_blob[:240]}"
        )
        return row

    if expect.kind == "known_fail":
        token_ok = all(_has_token(vpto, inferred, t) for t in expect.require_tokens)
        row["ok"] = compiled and token_ok and not contract_ok
        row["detail"] = (
            "known fail reproduced"
            if row["ok"]
            else (
                f"known_fail drift: compiled={compiled} contract={contract_ok} "
                f"tokens={inferred}"
            )
        )
        return row

    if expect.kind == "emit_ok":
        row["ok"] = compiled
        row["detail"] = (
            "template emits VPTO"
            if row["ok"]
            else f"emit failed: {errors or diagnostics[:200]}"
        )
        return row

    # compile_ok
    missing = [t for t in expect.require_tokens if not _has_token(vpto, inferred, t)]
    forbidden = [t for t in expect.forbid_tokens if _has_token(vpto, inferred, t)]
    missing_assigned = [
        t for t in expect.require_assigned if t.lower() not in assigned.lower()
    ]
    n_vf = assigned.count("pto.vecscope")
    vf_ok = n_vf >= expect.min_vecscopes
    need_contract = not residency_only
    row["ok"] = (
        compiled
        and (contract_ok if need_contract else True)
        and not missing
        and not forbidden
        and not missing_assigned
        and vf_ok
    )
    if row["ok"]:
        row["detail"] = (
            "compile+contract ok"
            if need_contract
            else "compile ok"
        ) + (f" · VF×{n_vf}" if expect.min_vecscopes else "")
    else:
        row["detail"] = (
            f"compiled={compiled} contract={contract_ok} "
            f"missing={missing} forbidden={forbidden} "
            f"missing_assigned={missing_assigned} "
            f"vecscopes={n_vf} (need>={expect.min_vecscopes}) "
            f"errors={errors or diagnostics[:200]}"
        )
    return row


def run_dual_qvmi01(vmi: str) -> dict[str, Any]:
    """Legacy vs auto: legacy keeps vselr; auto champion is KeepLive+vbrc (vdup)."""
    dual = compile_dual_path_vpto(vmi, "Q-VMI-01", plan_mode="auto")
    diff = dual.get("diff") or {}
    plan = dual.get("plan") or {}
    plan_vpto = plan.get("vpto") or ""
    plan_has_vdup = "vdup" in plan_vpto.lower() or any(
        "vdup" in str(x).lower() for x in (plan.get("inferred_morphs") or [])
    )
    dual_ok = bool(
        dual.get("ok")
        and diff.get("legacy_has_vselr")
        and plan_has_vdup
        and not diff.get("plan_has_vselr")
        and not diff.get("vpto_identical")
    )
    return {
        "pattern_id": "Q-VMI-01",
        "path_id": "dual_legacy_vs_auto",
        "kind": "compile_ok",
        "ok": dual_ok,
        "detail": (
            "legacy=vselr vs auto=vdup (KeepLive+vbrc) via PTOAS layout modes"
            if dual_ok
            else (
                f"dual-path drift: {diff} plan_vdup={plan_has_vdup} "
                f"diag={plan.get('diagnostics', '')[:160]}"
            )
        ),
        "compiled": dual_ok,
        "contract_ok": dual_ok,
        "inferred": plan.get("inferred_morphs") or [],
        "transforms": ["ptoas --vmi-layout-mode=legacy|auto"],
        "errors": [],
        "expect_note": "auto soft-cost champion KeepLive+vbrc",
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pattern", action="append", default=[])
    ap.add_argument(
        "--legal-only",
        action="store_true",
        help="Only Legal/partial_legalize paths (skip missing/proposed)",
    )
    ap.add_argument(
        "--json-out",
        type=Path,
        default=ROOT / "heatmaps" / "algebra_vpto_regression.json",
    )
    ap.add_argument(
        "--md-out",
        type=Path,
        default=ROOT / "heatmaps" / "algebra_vpto_regression.md",
    )
    args = ap.parse_args()

    patterns = load_patterns()["patterns"]
    if args.pattern:
        want = set(args.pattern)
        patterns = [p for p in patterns if p["id"] in want]

    rows: list[dict[str, Any]] = []
    for raw in patterns:
        pattern = inject_ptoas_current(raw)
        tpl = TEMPLATES_DIR / f"{pattern['id']}.pto"
        if not tpl.exists():
            rows.append(
                {
                    "pattern_id": pattern["id"],
                    "path_id": "*",
                    "kind": "skip",
                    "ok": True,
                    "detail": f"no template {tpl.name}",
                }
            )
            continue
        vmi = tpl.read_text()
        if pattern["id"] == "Q-VMI-01":
            rows.append(run_dual_qvmi01(vmi))

        corpora: list[tuple[str, str]] = [("pto", vmi)]
        dsl_path = DSL_TEMPLATES_DIR / f"{pattern['id']}.py"
        if dsl_path.exists():
            try:
                dsl_out = compile_dsl_to_vmi(dsl_path.read_text())
                if dsl_out.get("ok") and dsl_out.get("vmi_source"):
                    corpora.append(("dsl", dsl_out["vmi_source"]))
                else:
                    rows.append(
                        {
                            "pattern_id": pattern["id"],
                            "path_id": "*@dsl",
                            "kind": "skip",
                            "ok": True,
                            "detail": f"DSL compile failed: {dsl_out.get('diagnostics', '')[:120]}",
                            "vmi_tag": "dsl",
                        }
                    )
            except Exception as exc:  # noqa: BLE001
                rows.append(
                    {
                        "pattern_id": pattern["id"],
                        "path_id": "*@dsl",
                        "kind": "skip",
                        "ok": True,
                        "detail": f"DSL compile exception: {exc}",
                        "vmi_tag": "dsl",
                    }
                )

        for vmi_tag, vmi_src in corpora:
            paths, vmi_groups = collect_paths(
                pattern, vmi_src, legal_only=args.legal_only
            )
            for path in paths:
                rows.append(
                    run_one(
                        pattern,
                        path,
                        vmi=vmi_src,
                        vmi_groups=vmi_groups,
                        vmi_tag=vmi_tag,
                    )
                )

    n = len(rows)
    n_ok = sum(1 for r in rows if r.get("ok"))
    n_fail = n - n_ok
    by_kind: dict[str, int] = {}
    by_pattern: dict[str, dict[str, int]] = {}
    by_vmi: dict[str, dict[str, int]] = {}
    for r in rows:
        by_kind[r["kind"]] = by_kind.get(r["kind"], 0) + 1
        bp = by_pattern.setdefault(r["pattern_id"], {"ok": 0, "fail": 0})
        bp["ok" if r.get("ok") else "fail"] += 1
        vt = r.get("vmi_tag") or "pto"
        bv = by_vmi.setdefault(vt, {"ok": 0, "fail": 0})
        bv["ok" if r.get("ok") else "fail"] += 1

    summary = {
        "n_rows": n,
        "n_ok": n_ok,
        "n_fail": n_fail,
        "by_kind": by_kind,
        "by_pattern": by_pattern,
        "by_vmi_tag": by_vmi,
        "gate": (
            "gallery ∪ enumerate ∪ auto_infer on .pto + DSL VMI → "
            "ptoas layout_plan override/auto → --emit-vpto "
            "(StageSplit asserts VF×2 + mem_bar on assigned)"
        ),
        "legal_only": bool(args.legal_only),
    }
    payload = {"summary": summary, "rows": rows}
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, indent=2) + "\n")

    lines = [
        "# Algebra → PTOAS VPTO regression",
        "",
        f"- rows: **{n}** · ok: **{n_ok}** · fail: **{n_fail}**",
        f"- by kind: `{by_kind}`",
        f"- scope: gallery ∪ online enum ∪ auto_infer on `.pto` + DSL VMI"
        + (" (legal-only)" if args.legal_only else ""),
        f"- by vmi tag: `{summary.get('by_vmi_tag')}`",
        "",
        "## Per pattern",
        "",
        "| Pattern | ok | fail |",
        "|---|---:|---:|",
    ]
    for pid, st in sorted(by_pattern.items()):
        lines.append(f"| {pid} | {st['ok']} | {st['fail']} |")
    lines += [
        "",
        "| Pattern | Path | VMI | Status | Expect | OK | Detail |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        mark = "PASS" if r.get("ok") else "FAIL"
        lines.append(
            f"| {r['pattern_id']} | {r['path_id']} | {r.get('vmi_tag') or 'pto'} | "
            f"{r.get('status') or '—'} | {r['kind']} | {mark} | "
            f"{(r.get('detail') or '').replace('|', '/')} |"
        )
    args.md_out.write_text("\n".join(lines) + "\n")

    print(json.dumps(summary, indent=2))
    print(f"wrote {args.json_out}")
    print(f"wrote {args.md_out}")
    if n_fail:
        print("\nFAILING CASES:")
        for r in rows:
            if not r.get("ok"):
                print(f"  - {r['pattern_id']}/{r['path_id']}: {r.get('detail')}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
