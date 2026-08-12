#!/usr/bin/env python3
"""Fit B2 claims against opsim CA rows in path_variants.jsonl."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JSONL = ROOT / "heatmaps" / "path_variants.jsonl"
OUT = ROOT / "heatmaps" / "opsim_fit.json"


def load_opsim() -> dict[str, dict]:
    by: dict[str, dict] = {}
    if not JSONL.exists():
        return by
    for line in JSONL.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("source") != "wave1_opsim_ca":
            continue
        by[r["cell_id"]] = r
    return by


def epc(by: dict, cell: str) -> float | None:
    r = by.get(cell)
    return None if not r else r.get("elem_per_cyc")


def main() -> None:
    by = load_opsim()
    claims = []

    def check(name: str, ok: bool, detail: str):
        claims.append({"claim": name, "ok": ok, "detail": detail})

    # cast_back: compact/E2B beats in-reg vbrc (P0-SW)
    c_compact = epc(by, "cast_back__compact_st_brc_e2b_ld__G8")
    c_vbrc = epc(by, "cast_back__keeplive_vbrc__G8")
    if c_compact is not None and c_vbrc is not None:
        check(
            "cast_back_E2B_beats_vbrc",
            c_compact > c_vbrc,
            f"compact={c_compact:.4f} vbrc={c_vbrc:.4f}",
        )

    # same-VF: keeplive vbrc beats forced 2-VF ub path (split tax)
    pb_vbrc = epc(by, "per_block__keeplive_vbrc__G8")
    pb_ub = epc(by, "per_block__compact_st_brc_e2b_ld__G8")
    if pb_vbrc is not None and pb_ub is not None:
        check(
            "per_block_keeplive_beats_ub_spill",
            pb_vbrc > pb_ub,
            f"vbrc={pb_vbrc:.4f} ub={pb_ub:.4f}",
        )

    pt_vbrc = epc(by, "per_token__keeplive_vbrc__G8")
    pt_split = epc(by, "per_token__split_vf__G8")
    if pt_vbrc is not None and pt_split is not None:
        check(
            "per_token_keeplive_beats_split_vf",
            pt_vbrc > pt_split,
            f"vbrc={pt_vbrc:.4f} split={pt_split:.4f} (H1: avoid forced split)",
        )

    # split_vf ≡ compact for per_token builder (both 2-VF ub)
    pt_ub = epc(by, "per_token__compact_st_brc_e2b_ld__G8")
    if pt_ub is not None and pt_split is not None:
        check(
            "per_token_compact_eq_split_builder",
            abs(pt_ub - pt_split) < 1e-9,
            f"compact={pt_ub} split={pt_split}",
        )

    report = {
        "n_opsim_cells": len(by),
        "cells": sorted(by),
        "all_ok": all(c["ok"] for c in claims) if claims else False,
        "claims": claims,
        "note": (
            "vselr cells currently compile-illegal on this TileLang/PTOAS stack; "
            "ui8 SF group_store omitted from quant morph microbench."
        ),
    }
    OUT.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
