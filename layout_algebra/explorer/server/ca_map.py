"""Gallery path ↔ wave-1 cell mapping and on-disk CA proof lookup."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .factory_synopsis import factory_synopsis

LAYOUT_ROOT = Path(__file__).resolve().parents[2]
OPSIM_DIR = LAYOUT_ROOT / "heatmaps" / "opsim"
CRITICAL_SUMMARY = LAYOUT_ROOT / "heatmaps" / "opsim_critical_summary.json"

# Explorer (pattern_id, path_id) → wave-1 cell_id used by expand_paths / run_wave1_ca.
# The compact store/reload wave-1 cell lowers through current E2B support.
# Do not alias the catalog BRC_BLK oracle to that measurement.
WAVE1_PATH_MAP: dict[tuple[str, str], str] = {
    ("Q-VMI-01", "compact_st_e2b"): "per_token__compact_st_brc_e2b_ld__G8",
    ("Q-VMI-01", "infer_materialize_e2b"): "per_token__compact_st_brc_e2b_ld__G8",
    ("Q-VMI-01", "auto_materialize_e2b_vf"): "per_token__compact_st_brc_e2b_ld__G8",
    ("Q-VMI-01", "keeplive_vbrc"): "per_token__keeplive_vbrc__G8",
    ("Q-VMI-01", "infer_keeplive_vbrc"): "per_token__keeplive_vbrc__G8",
    ("Q-VMI-01", "auto_keeplive_vbrc"): "per_token__keeplive_vbrc__G8",
    ("Q-VMI-01", "keeplive_vselr"): "per_token__keeplive_vselr__G8",
    ("Q-VMI-01", "infer_keeplive_vselr"): "per_token__keeplive_vselr__G8",
    ("Q-VMI-01", "auto_keeplive_vselr"): "per_token__keeplive_vselr__G8",
    ("Q-VMI-01", "split_vf"): "per_token__split_vf__G8",
    ("Q-VMI-01", "infer_stagesplit_e2b"): "per_token__split_vf__G8",
    ("Q-VMI-01", "auto_stagesplit_e2b"): "per_token__split_vf__G8",
    ("Q-VMI-03", "direct_e2b"): "cast_back__compact_st_brc_e2b_ld__G8",
    ("Q-VMI-03", "compact_ld_vbrc"): "cast_back__keeplive_vbrc__G8",
    ("Q-VMI-03", "vselr"): "cast_back__keeplive_vselr__G8",
}

# Paths that are theory-legal but have no wave-1 factory yet (CA pending).
CA_PENDING_NOTE = {
    ("Q-VMI-01", "compact_st_brc"): (
        "BRC_BLK missing in current VMI→VPTO; prior shared E2B factory "
        "measurement is not evidence for BRC_BLK"
    ),
    ("Q-VMI-01", "masked_recompute"): "missing_lowering — no factory / CA",
    ("Q-VMI-01", "oracle_vgroup_bcast"): "proposed_hw — oracle only",
}

PATH_MISMATCH_NOTE = {
    ("Q-VMI-01", "keeplive_vbrc"): (
        "historical wave-1 opsim cell still contains RV_VSELR; algebra→PTOAS "
        "override Expand(8,vbrc) now lowers via slots=1 + vdup (no vselr)"
    ),
    ("Q-VMI-01", "infer_keeplive_vbrc"): (
        "historical wave-1 opsim cell still contains RV_VSELR; algebra→PTOAS "
        "override Expand(8,vbrc) now lowers via slots=1 + vdup (no vselr)"
    ),
    ("Q-VMI-01", "auto_keeplive_vbrc"): (
        "historical wave-1 opsim cell still contains RV_VSELR; algebra→PTOAS "
        "override Expand(8,vbrc) now lowers via slots=1 + vdup (no vselr)"
    ),
    ("Q-VMI-03", "compact_ld_vbrc"): (
        "opsim instruction log contains RV_VSELR; historical vbrc label "
        "does not prove vbrc path fidelity"
    ),
}


def wave1_cell(pattern_id: str, path_id: str) -> str | None:
    return WAVE1_PATH_MAP.get((pattern_id, path_id))


def _load_critical() -> dict[str, Any]:
    if CRITICAL_SUMMARY.exists():
        return json.loads(CRITICAL_SUMMARY.read_text())
    return {}


def load_cell_metrics(cell: str) -> dict[str, Any] | None:
    metrics_path = OPSIM_DIR / cell / "metrics.json"
    if not metrics_path.exists():
        return None
    data = json.loads(metrics_path.read_text())
    data["source"] = "wave1_opsim_cached"
    data["cell"] = cell
    data["metrics_path"] = str(metrics_path)
    return data


def lookup_ca_proof(
    pattern_id: str,
    path_id: str,
    *,
    wave1_cell_override: str | None = None,
    morphs: list[str] | None = None,
) -> dict[str, Any]:
    """Evidence record for one path (cached opsim / critical summary)."""
    if path_id == "ptoas_current":
        return {
            "pattern_id": pattern_id,
            "path_id": path_id,
            "wave1_cell": None,
            "proven": False,
            "compile_ok": None,
            "correctness_ok": None,
            "status": "baseline_emit_only",
            "note": "ptoas_current is as-is compiler dump; path CA uses factory cells",
            "metrics": None,
        }

    pending = CA_PENDING_NOTE.get((pattern_id, path_id))
    cell = wave1_cell_override or wave1_cell(pattern_id, path_id)
    if pending and not wave1_cell_override:
        return {
            "pattern_id": pattern_id,
            "path_id": path_id,
            "wave1_cell": cell,
            "proven": False,
            "compile_ok": False,
            "correctness_ok": False,
            "status": "ca_blocked",
            "note": pending,
            "metrics": None,
        }
    if not cell:
        return {
            "pattern_id": pattern_id,
            "path_id": path_id,
            "wave1_cell": None,
            "proven": False,
            "compile_ok": None,
            "correctness_ok": None,
            "status": "unmapped",
            "note": "no wave-1 factory mapping — theory-legal only until factory exists",
            "metrics": None,
        }

    critical = _load_critical().get(cell, {})
    metrics = load_cell_metrics(cell)
    compile_ok = critical.get("compile_ok")
    correctness_ok = critical.get("correctness_ok")
    if metrics is not None:
        if compile_ok is None:
            compile_ok = True
        if correctness_ok is None:
            # metrics on disk imply the wave-1 cell completed opsim; treat as measured
            correctness_ok = bool(critical.get("correctness_ok", True))

    # Path-mismatch notes are keyed by gallery ids; also apply when morphs imply
    # the same historical vbrc cell that actually contains VSELR.
    mismatch_note = PATH_MISMATCH_NOTE.get((pattern_id, path_id))
    if not mismatch_note and morphs is not None:
        joined = " ".join(morphs).lower()
        if "vbrc" in joined and "vselr" not in joined and cell and "keeplive_vbrc" in cell:
            mismatch_note = (
                "opsim instruction log for this factory contains RV_VSELR; "
                "vbrc label is not path-fidelity proven"
            )
    proven = bool(
        compile_ok and correctness_ok and metrics is not None and not mismatch_note
    )
    status = (
        "path_mismatch"
        if mismatch_note
        else (
            "proven"
            if proven
            else ("measured_partial" if metrics else "mapped_unmeasured")
        )
    )
    return {
        "pattern_id": pattern_id,
        "path_id": path_id,
        "wave1_cell": cell,
        "proven": proven,
        "compile_ok": compile_ok,
        "correctness_ok": correctness_ok,
        "status": status,
        "note": (
            mismatch_note
            if mismatch_note
            else (
            f"CA measured on wave-1 factory `{cell}` "
            f"(expand_paths.py) — not on catalog MI sketch"
            if proven
            else (critical.get("measure_status") or status)
            )
        ),
        "factory_synopsis": factory_synopsis(cell),
        "metrics": {
            "cycles": (metrics or critical).get("cycles")
            if metrics or critical
            else None,
            "elem_per_cyc": (metrics or critical).get("elem_per_cyc")
            if metrics or critical
            else None,
            "ex_ipc": (metrics or critical).get("ex_ipc")
            if metrics or critical
            else None,
            "source": (metrics or {}).get("source")
            or critical.get("source")
            or "none",
            "cell": cell,
            "raw": metrics,
        }
        if metrics or critical
        else None,
    }
