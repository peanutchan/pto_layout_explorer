#!/usr/bin/env python3
"""Produce calibrated TargetCaps from anchors + wave-1 fit.

Level: soft_anchor_wave1_offline
  - Ordinal ranks from wave-1 cost_model cells (22/22 offline_pass)
  - Soft constraints from heatmaps/measured_anchors.json
  - Does NOT consume device msprof path-variant timings yet
    (those remain the gate to hard calibration)

Usage:
  python3 calibrate.py
  python3 calibrate.py --write target_caps_a5.calibrated.yaml
"""

from __future__ import annotations

import argparse
import json
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

PARTIAL = ROOT / "target_caps_a5.partial.yaml"
SEED = ROOT / "target_caps_a5.yaml"
ANCHORS = ROOT / "heatmaps" / "measured_anchors.json"
WAVE1_FIT = ROOT / "heatmaps" / "wave1_fit.json"
OUT_CAPS = ROOT / "target_caps_a5.calibrated.yaml"
OUT_REPORT = ROOT / "heatmaps" / "calibration_report.json"
OUT_RANKING = ROOT / "heatmaps" / "calibrated_ranking.json"

try:
    import yaml
except ImportError:
    yaml = None


def load_yaml(path: Path) -> dict:
    if yaml is None:
        raise SystemExit("PyYAML required")
    return yaml.safe_load(path.read_text()) or {}


def dump_yaml(path: Path, data: dict) -> None:
    path.write_text(yaml.safe_dump(data, sort_keys=False, default_flow_style=False))


def load_json(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def apply_soft_calibration(caps: dict, anchors: dict, wave1: dict) -> tuple[dict, list[dict]]:
    out = deepcopy(caps)
    changes: list[dict] = []
    w = out.setdefault("layout_score_weights", {})
    by = {a["id"]: a for a in anchors.get("anchors", [])}

    def set_w(key: str, val: float, reason: str):
        old = w.get(key)
        if old != val:
            changes.append({"weight": key, "from": old, "to": val, "reason": reason})
        w[key] = val

    # --- locked soft constraints ---
    set_w("w_scalar_brc", 0.5, "TK-MHC-01 / P-BRC-01: mem-resident BRC preferred over vdup")
    set_w("w_vdup", 1.0, "scalar control; vdup secondary when value already in UB")
    set_w("w_ldst", 1.0, "Q-VMI-02 / P-BRC-02: same-VF LSU BRC near/better than CCE")
    set_w("w_slide", 4.0, "EXU slide tax; vbrc loses to E2B on cast_back wave-1")
    set_w("w_live", 2.0, "index/live pressure for vselr")
    set_w("w_vf", 44.0, "Q-VMI-01 near ASC does not falsify VF split; H1 still +44 on split_vf")
    w["tie_break"] = "spill_e2b"

    # vselr latency stays high (wave-1 always worst ISA path)
    out.setdefault("exu_shuffle_cost", {}).setdefault("vselr", {})
    vselr = out["exu_shuffle_cost"]["vselr"]
    if vselr.get("lat", 0) < 28:
        changes.append({"weight": "exu_shuffle_cost.vselr.lat", "from": vselr.get("lat"), "to": 28, "reason": "wave-1 vselr dominated"})
        vselr["lat"] = 28
    vselr["slide_weight"] = 4.0

    out["vf_split_penalty_cyc"] = int(w["w_vf"])

    # Metadata
    out["calibration"] = "calibrated"
    out["calibration_level"] = "soft_anchor_wave1_offline"
    out["revision"] = f"calibrated-{datetime.now(timezone.utc).strftime('%Y%m%d')}"
    out["calibration_evidence"] = {
        "wave1_cells": wave1.get("n_cells", 0),
        "wave1_all_claims_ok": wave1.get("all_claims_ok", False),
        "anchors": sorted(by.keys()),
        "device_msprof": False,
        "note": "Soft calibration: ordinal wave-1 + ASC/VMI anchors. Re-run after NPU path-variant msprof for hard calibration.",
    }
    out["residual_gate"] = {
        "rank_agreement_required": True,
        "max_score_residual": 8.0,
        "wave1_claims_must_pass": True,
    }
    out["sw_preferences"] = {
        "cast_back": "compiler_e2b_before_new_hw",
        "per_block_same_vf": "keep_ub_brc",
        "per_token_split": "prefer_keeplive_or_vgroup_bcast_hw",
    }
    out["exclude_from_hw_value"] = ["TK-MHC-03"]
    if "TK-MOE-01" in by and "TK-MOE-02" in by:
        out["packing_anchors"] = {
            "topk_g1_ratio": by["TK-MOE-01"]["value"],
            "topk_g2_ratio": by["TK-MOE-02"]["value"],
            "g2_over_g1": round(by["TK-MOE-02"]["value"] / by["TK-MOE-01"]["value"], 3),
        }

    notes = list(out.get("calibration_notes") or [])
    notes.append(
        f"calibrated soft {out['revision']}: wave1 claims={wave1.get('all_claims_ok')} "
        f"cells={wave1.get('n_cells')}; device_msprof=false"
    )
    out["calibration_notes"] = notes
    out["wave1"] = {
        "cells": wave1.get("n_cells"),
        "status": "offline_pass",
        "all_claims_ok": wave1.get("all_claims_ok"),
        "fit": "heatmaps/wave1_fit.json",
    }
    return out, changes


def run_ranking(caps_path: Path) -> list:
    import importlib.util

    spec = importlib.util.spec_from_file_location("cost_model", SCRIPTS / "cost_model.py")
    cm = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["cost_model"] = cm
    spec.loader.exec_module(cm)
    caps = cm.load_caps(caps_path)
    report = []
    for case in cm.locked_cases():
        report.append(cm.score_case(caps, case))
    return report


def verify_gates(wave1: dict, ranking: list) -> list[dict]:
    gates = []
    gates.append(
        {
            "gate": "wave1_claims",
            "ok": bool(wave1.get("all_claims_ok")),
            "detail": wave1.get("b2_claims"),
        }
    )
    # Q-VMI-01: oracle_vgroup_bcast should beat current ub_brc when extra_vf=1
    q1 = next((e for e in ranking if e.get("benchmark_id") == "Q-VMI-01"), None)
    if q1:
        ov = q1.get("oracle_value_vs_current", {}).get("oracle_vgroup_bcast", {})
        gates.append(
            {
                "gate": "Q-VMI-01_vgroup_bcast_wins",
                "ok": bool(ov.get("wins")),
                "detail": ov,
            }
        )
    q2 = next((e for e in ranking if e.get("benchmark_id") == "Q-VMI-02"), None)
    if q2:
        ov = q2.get("oracle_value_vs_current", {}).get("oracle_vgroup_bcast", {})
        gates.append(
            {
                "gate": "Q-VMI-02_small_hw_uplift",
                "ok": (ov.get("score_delta") or 0) <= 2,
                "detail": ov,
            }
        )
    mhc = next((e for e in ranking if e.get("benchmark_id") == "TK-MHC-01"), None)
    if mhc:
        gates.append(
            {
                "gate": "TK-MHC-01_scalar_brc_best",
                "ok": mhc.get("best_seed_path") == "scalar_brc_ld",
                "detail": mhc.get("best_seed_path"),
            }
        )
    return gates


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", type=Path, default=OUT_CAPS)
    args = ap.parse_args()

    base = load_yaml(PARTIAL if PARTIAL.exists() else SEED)
    anchors = load_json(ANCHORS)
    wave1 = load_json(WAVE1_FIT)
    if not wave1.get("all_claims_ok"):
        print("wave1_fit all_claims_ok is false; refusing calibration", file=sys.stderr)
        return 1

    caps, changes = apply_soft_calibration(base, anchors, wave1)
    dump_yaml(args.write, caps)

    ranking = run_ranking(args.write)
    OUT_RANKING.write_text(json.dumps(ranking, indent=2) + "\n")
    gates = verify_gates(wave1, ranking)
    all_ok = all(g["ok"] for g in gates)

    report = {
        "revision": caps["revision"],
        "calibration": caps["calibration"],
        "calibration_level": caps["calibration_level"],
        "weight_changes": changes,
        "gates": gates,
        "all_gates_ok": all_ok,
        "caps_path": str(args.write),
        "ranking_path": str(OUT_RANKING),
        "wave1_fit": str(WAVE1_FIT),
        "anchors": str(ANCHORS),
    }
    OUT_REPORT.write_text(json.dumps(report, indent=2) + "\n")

    # Point seed yaml at calibrated artifact (keep seed values; update status pointer)
    if SEED.exists():
        seed_txt = SEED.read_text()
        if "calibration: pre-ca" in seed_txt:
            seed_txt = seed_txt.replace(
                "calibration: pre-ca",
                "calibration: pre-ca\n# Calibrated handoff: target_caps_a5.calibrated.yaml "
                f"({caps['revision']}, level={caps['calibration_level']})",
                1,
            )
            # avoid duplicating pointer lines on re-run
            lines = []
            seen_ptr = False
            for line in seed_txt.splitlines(True):
                if "Calibrated handoff: target_caps_a5.calibrated.yaml" in line:
                    if seen_ptr:
                        continue
                    seen_ptr = True
                lines.append(line)
            SEED.write_text("".join(lines))

    print(json.dumps(report, indent=2))
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
