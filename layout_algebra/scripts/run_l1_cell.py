#!/usr/bin/env python3
"""Expand L1 rule matrices into runnable cells and score them offline.

Usage:
  python3 run_l1_cell.py --expand          # write L1_cells into verification_matrix.json
  python3 run_l1_cell.py --all-offline     # score all todo L1 cells
  python3 run_l1_cell.py --cell R1__TK-MHC-01__scalar_brc_ld
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
MATRIX = ROOT / "verification_matrix.json"
JSONL = ROOT / "heatmaps" / "l1_variants.jsonl"
CAPS = ROOT / "target_caps_a5.calibrated.yaml"


def load_matrix() -> dict:
    return json.loads(MATRIX.read_text())


def save_matrix(doc: dict) -> None:
    MATRIX.write_text(json.dumps(doc, indent=2) + "\n")


def expand_cells(doc: dict) -> list[dict]:
    cells = []
    for block in doc.get("L1_rule_matrices", []):
        rule = block["rule"]
        for bench in block["benchmarks"]:
            for var in block["variants"]:
                cid = f"{rule}__{bench}__{var}"
                cells.append(
                    {
                        "id": cid,
                        "rule": rule,
                        "benchmark_id": bench,
                        "variant": var,
                        "status": "todo",
                        "legal": True,
                        "notes": "",
                    }
                )
    return cells


def import_cost_model():
    import importlib.util

    spec = importlib.util.spec_from_file_location("cost_model", SCRIPTS / "cost_model.py")
    cm = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["cost_model"] = cm
    spec.loader.exec_module(cm)
    return cm


def score_variant(cm, caps: dict, rule: str, variant: str) -> dict:
    """Map L1 variants to TargetCaps-relative scores (offline ordinal)."""
    w = caps["layout_score_weights"]
    lat = caps["latency_cyc"]
    exu = caps["exu_shuffle_cost"]
    slide = caps.get("slide_latency_cyc", {})

    # Lower score = better
    table = {
        # R1
        "scalar_brc_ld": w.get("w_scalar_brc", 0.5),
        "scalar_vdup": w.get("w_vdup", 1.0),
        # R2
        "direct_vcg": slide.get("vcgmax", 15) / lat["arith_pipe_v"],
        "fold_vcg": (slide.get("vcgmax", 15) / lat["arith_pipe_v"]) + w["w_ldst"] * 0.5,
        "masked_workaround": 4.0 * (slide.get("vcmax", 15) / lat["arith_pipe_v"]) + w["w_live"] * 2,
        "materialize_reduce": w["w_ldst"] * 2 + slide.get("vcmax", 15) / lat["arith_pipe_v"],
        # R3 / R3+R9 (reuse group-expand catalog)
        "keeplive_vbrc": w["w_slide"] * 1.0,
        "keeplive_vselr": w["w_slide"] * exu["vselr"]["slide_weight"] + w["w_live"],
        "compact_st_brc_e2b_ld": w["w_ldst"] * 1.0,
        "host_tile": w["w_ldst"] * 0.25 + 100.0,  # control; different contract
        "keeplive_exu": w["w_slide"] * 1.0,
        "split_vf": w["w_ldst"] + w["w_vf"],
        # R4
        "lsu_dintlv_intlv": w["w_ldst"] * 1.0,
        "norm_exu_shuffle": w["w_ldst"] + w["w_slide"],
        # R5+R6
        "lsu_pk_unpk_part": w["w_ldst"] * 1.0,
        "exu_pack_norm": w["w_slide"] + w["w_ldst"],
    }
    if variant not in table:
        return {"score": 999.0, "detail": f"unknown variant {variant}"}
    return {"score": float(table[variant]), "detail": f"rule={rule} caps-derived"}


def preferred_winner(rule: str) -> str | None:
    return {
        "R1": "scalar_brc_ld",
        "R2": "direct_vcg",
        "R3": "compact_st_brc_e2b_ld",  # or keeplive when same VF; ordinal among ISA
        "R3+R9": "compact_st_brc_e2b_ld",
        "R4": "lsu_dintlv_intlv",
        "R5+R6": "lsu_pk_unpk_part",
    }.get(rule)


def run_cell(cm, caps, cell: dict) -> dict:
    sc = score_variant(cm, caps, cell["rule"], cell["variant"])
    row = {
        "cell_id": cell["id"],
        "rule": cell["rule"],
        "benchmark_id": cell["benchmark_id"],
        "variant": cell["variant"],
        "score": sc["score"],
        "detail": sc["detail"],
        "status": "offline_pass",
        "measure_status": "skipped_no_npu",
        "ts": time.time(),
    }
    return row


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--expand", action="store_true")
    ap.add_argument("--all-offline", action="store_true")
    ap.add_argument("--cell", type=str, default=None)
    args = ap.parse_args()

    doc = load_matrix()
    if args.expand or "L1_cells" not in doc:
        cells = expand_cells(doc)
        # preserve existing status if re-expand
        old = {c["id"]: c for c in doc.get("L1_cells", [])}
        for c in cells:
            if c["id"] in old:
                c["status"] = old[c["id"]].get("status", "todo")
                c["result"] = old[c["id"]].get("result")
        doc["L1_cells"] = cells
        doc["summary"]["L1_cells_expanded"] = len(cells)
        save_matrix(doc)
        print(f"expanded {len(cells)} L1 cells", flush=True)
        if args.expand and not args.all_offline and not args.cell:
            return 0

    cm = import_cost_model()
    caps = cm.load_caps(CAPS if CAPS.exists() else ROOT / "target_caps_a5.partial.yaml")

    cells = doc["L1_cells"]
    if args.cell:
        todo = [c for c in cells if c["id"] == args.cell]
        if not todo:
            raise SystemExit(f"unknown cell {args.cell}")
    elif args.all_offline:
        todo = [c for c in cells if c.get("status") == "todo"]
    else:
        raise SystemExit("need --expand, --all-offline, or --cell")

    print(f"scoring {len(todo)} L1 cells", flush=True)
    JSONL.parent.mkdir(parents=True, exist_ok=True)
    by_id = {c["id"]: c for c in cells}
    for c in todo:
        row = run_cell(cm, caps, c)
        by_id[c["id"]]["status"] = row["status"]
        by_id[c["id"]]["result"] = {"score": row["score"], "variant": row["variant"]}
        with JSONL.open("a") as f:
            f.write(json.dumps(row) + "\n")
        print(f"[{row['status']}] {row['cell_id']} score={row['score']}", flush=True)

    doc["L1_cells"] = list(by_id.values())
    done = sum(1 for c in doc["L1_cells"] if c.get("status") != "todo")
    left = sum(1 for c in doc["L1_cells"] if c.get("status") == "todo")
    doc["summary"]["L1_done"] = done
    doc["summary"]["L1_todo"] = left
    save_matrix(doc)
    print(f"L1 done={done} todo={left}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
