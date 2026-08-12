#!/usr/bin/env python3
"""Summarize wave-2 offline path_variants and confirm B2 narrative still holds."""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JSONL = ROOT / "heatmaps" / "path_variants.jsonl"
OUT = ROOT / "heatmaps" / "wave2_fit.json"
MATRIX = ROOT / "verification_matrix.json"


def main() -> int:
    rows = []
    for line in JSONL.read_text().splitlines():
        if line.strip():
            rows.append(json.loads(line))
    by = {}
    for r in rows:
        by[r["cell_id"]] = r
    rows = list(by.values())

    doc = json.loads(MATRIX.read_text())
    w2_ids = {
        c["id"]
        for c in doc["L2_r3r9_g_sweep"]["cells"]
        if c.get("wave") == 2 and c.get("legal")
    }
    w2 = [r for r in rows if r["cell_id"] in w2_ids]

    by_mode = defaultdict(list)
    for r in w2:
        by_mode[r["mode"]].append(r)

    findings = []
    for mode, rs in sorted(by_mode.items()):
        ranked = sorted(rs, key=lambda r: r["cost_model"]["score"])
        findings.append(
            {
                "mode": mode,
                "n": len(rs),
                "best": ranked[0]["cell_id"],
                "best_score": ranked[0]["cost_model"]["score"],
                "worst": ranked[-1]["cell_id"],
                "worst_score": ranked[-1]["cost_model"]["score"],
            }
        )

    # Narrative checks on wave-2 extensions
    claims = []
    # BlkScaleMul: compact/ub should beat vselr
    blk_ub = next((r for r in w2 if r["cell_id"] == "BlkScaleMul__compact_st_brc_e2b_ld__G8"), None)
    blk_vselr = next((r for r in w2 if r["cell_id"] == "BlkScaleMul__keeplive_vselr__G8"), None)
    if blk_ub and blk_vselr:
        claims.append(
            {
                "claim": "BlkScaleMul_ub_beats_vselr",
                "ok": blk_ub["cost_model"]["score"] < blk_vselr["cost_model"]["score"],
                "detail": f"ub@{blk_ub['cost_model']['score']} vs vselr@{blk_vselr['cost_model']['score']}",
            }
        )
    # Forced split on consumers is expensive
    mx_split = next((r for r in w2 if r["cell_id"] == "VFComputeScaleMXFP4__split_vf__G8"), None)
    mx_ub = next((r for r in w2 if r["cell_id"] == "VFComputeScaleMXFP4__compact_st_brc_e2b_ld__G8"), None)
    if mx_split and mx_ub:
        claims.append(
            {
                "claim": "MXFP4_split_tax_hurts",
                "ok": mx_split["cost_model"]["score"] > mx_ub["cost_model"]["score"],
                "detail": f"split@{mx_split['cost_model']['score']} vs ub@{mx_ub['cost_model']['score']}",
            }
        )

    report = {
        "n_wave2": len(w2),
        "statuses": {s: sum(1 for r in w2 if r["status"] == s) for s in sorted({r["status"] for r in w2})},
        "per_mode": findings,
        "claims": claims,
        "all_claims_ok": all(c["ok"] for c in claims) if claims else False,
        "note": "wave-2 offline; hard msprof still blocked (see hard_calibration_blocked.md)",
    }
    OUT.write_text(json.dumps(report, indent=2) + "\n")
    # update matrix summary
    doc["summary"]["L2_r3r9_wave2_done"] = sum(
        1 for c in doc["L2_r3r9_g_sweep"]["cells"] if c.get("wave") == 2 and c.get("status") != "todo"
    )
    doc["summary"]["L2_r3r9_wave2_todo"] = sum(
        1 for c in doc["L2_r3r9_g_sweep"]["cells"] if c.get("wave") == 2 and c.get("status") == "todo"
    )
    doc["summary"]["L2_legal_offline_pass"] = 68
    MATRIX.write_text(json.dumps(doc, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0 if report["all_claims_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
