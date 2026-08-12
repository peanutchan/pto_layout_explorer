#!/usr/bin/env python3
"""Emit / summarize the verification matrix for layout-algebra A2 full CA.

Usage:
  python3 verification_status.py
  python3 verification_status.py --wave 1
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "verification_matrix.json"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--wave", type=int, default=None, help="Filter L2 wave (1/2)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    doc = json.loads(MATRIX.read_text())
    s = doc["summary"]
    counts = doc["L2_r3r9_g_sweep"].get("counts", {})
    cells = doc["L2_r3r9_g_sweep"]["cells"]
    if args.wave is not None:
        cells = [c for c in cells if c.get("wave") == args.wave]

    if args.json:
        print(json.dumps({"summary": s, "l2_counts": counts, "cells": cells}, indent=2))
        return 0

    print("# Layout algebra verification status\n")
    print("## Plan layers")
    print(f"  L0 locked IDs (core):     {s['L0_locked_ids_core']}")
    print(f"  L0 + PT shape expand:     {s['L0_with_pt_shape_expand']}")
    print(f"  L1 rule-matrix cells:     {s['L1_rule_matrix_cells']}")
    print(f"  L2 R3+R9 raw cells:       {s['L2_r3r9_raw_cells']}")
    print(f"  L2 runnable estimate:     {s['L2_r3r9_runnable_estimate']}")
    print(f"  L3 TileKernels rows:      {s['L3_tilekernels_rows']}")
    print(f"  Partial residuals:        {s['partial_residuals_ok']}/{s['partial_residuals_done']} OK")
    print()
    print("## L2 expanded counts")
    for k, v in counts.items():
        print(f"  {k:10s} {v}")
    print()
    todo = [c for c in cells if c.get("status") == "todo"]
    print(f"## Showing {len(cells)} cells ({len(todo)} todo)")
    for c in cells:
        flag = "LEGAL" if c["legal"] else "SKIP "
        print(f"  [{flag}] wave{c['wave']} {c['id']:48s} {c['notes']}")
    print()
    print("Next: implement wave-1 variants for Q-VMI-01/02/03, collect path_variants.jsonl")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
