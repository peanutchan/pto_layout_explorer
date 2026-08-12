#!/usr/bin/env python3
"""Fit L1 offline scores: per-rule winner must match preferred morph."""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "verification_matrix.json"
JSONL = ROOT / "heatmaps" / "l1_variants.jsonl"
OUT = ROOT / "heatmaps" / "l1_fit.json"

PREFERRED = {
    "R1": "scalar_brc_ld",
    "R2": "direct_vcg",
    "R3": None,  # depends on bench; check host_tile never wins
    "R3+R9": "compact_st_brc_e2b_ld",
    "R4": "lsu_dintlv_intlv",
    "R5+R6": "lsu_pk_unpk_part",
}


def main() -> int:
    rows = {}
    if JSONL.exists():
        for line in JSONL.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                rows[r["cell_id"]] = r
    doc = json.loads(MATRIX.read_text())
    cells = doc.get("L1_cells", [])

    by_rule_bench: dict[tuple[str, str], list] = defaultdict(list)
    for c in cells:
        r = rows.get(c["id"]) or {
            "cell_id": c["id"],
            "rule": c["rule"],
            "benchmark_id": c["benchmark_id"],
            "variant": c["variant"],
            "score": (c.get("result") or {}).get("score", 999),
            "status": c.get("status"),
        }
        by_rule_bench[(c["rule"], c["benchmark_id"])].append(r)

    claims = []
    per_group = []
    for (rule, bench), rs in sorted(by_rule_bench.items()):
        ranked = sorted(rs, key=lambda x: x["score"])
        best = ranked[0]
        pref = PREFERRED.get(rule)
        ok = True
        detail = f"best={best['variant']}@{best['score']}"
        if pref is not None:
            ok = best["variant"] == pref
            detail += f" prefer={pref}"
        if rule == "R3":
            # host_tile must never be best
            ok = best["variant"] != "host_tile"
            detail += " (host_tile must not win)"
        if rule == "R2" and bench == "P-RED-01":
            # masked workaround must lose to direct
            masked = next((x for x in rs if x["variant"] == "masked_workaround"), None)
            direct = next((x for x in rs if x["variant"] == "direct_vcg"), None)
            if masked and direct:
                ok = direct["score"] < masked["score"]
                detail = f"direct@{direct['score']} < masked@{masked['score']}"
        claims.append({"rule": rule, "benchmark_id": bench, "ok": ok, "detail": detail})
        per_group.append(
            {
                "rule": rule,
                "benchmark_id": bench,
                "ranking": [{"variant": x["variant"], "score": x["score"]} for x in ranked],
            }
        )

    report = {
        "n_cells": len(cells),
        "n_scored": len(rows),
        "claims": claims,
        "all_claims_ok": all(c["ok"] for c in claims) if claims else False,
        "per_group": per_group,
        "note": "L1 offline caps-derived ordinal ranks; device msprof pending",
    }
    OUT.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"n_cells": report["n_cells"], "all_claims_ok": report["all_claims_ok"],
                      "fails": [c for c in claims if not c["ok"]]}, indent=2))
    return 0 if report["all_claims_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
