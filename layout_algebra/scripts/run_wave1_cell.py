#!/usr/bin/env python3
"""Run one wave-1/2 CA cell (or --next / --all-offline).

Usage:
  python3 run_wave1_cell.py --cell per_token__compact_st_brc_e2b_ld__G8
  python3 run_wave1_cell.py --next
  python3 run_wave1_cell.py --all-offline              # wave-1
  python3 run_wave1_cell.py --wave 2 --all-offline     # wave-2 (46 legal)

Env:
  TORCH_DEVICE_BACKEND_AUTOLOAD=0   # when CANN/torch_npu unavailable
  WAVE1_TRY_COMPILE=1               # attempt tilelang.compile (needs NPU adapter)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))

from variants.expand_paths import (  # noqa: E402
    WAVE1_ORDER,
    build_expand_kernel,
    describe_cell,
    parse_cell_id,
)

MATRIX_PATH = ROOT / "verification_matrix.json"
JSONL_PATH = ROOT / "heatmaps" / "path_variants.jsonl"
COST_MODEL = SCRIPTS / "cost_model.py"

BENCHMARK_FOR_MODE = {
    "per_token": "Q-VMI-01",
    "per_block": "Q-VMI-02",
    "cast_back": "Q-VMI-03",
    "BlkScaleMul": "P-BRC-02",
    "VFComputeScaleMXFP4": "P-BRC-04",
}


def load_matrix() -> dict:
    return json.loads(MATRIX_PATH.read_text())


def save_matrix(doc: dict) -> None:
    MATRIX_PATH.write_text(json.dumps(doc, indent=2) + "\n")


def find_cell(doc: dict, cell_id: str) -> dict | None:
    for c in doc["L2_r3r9_g_sweep"]["cells"]:
        if c["id"] == cell_id:
            return c
    return None


def wave_order(doc: dict, wave: int) -> list[str]:
    if wave == 1:
        return list(WAVE1_ORDER)
    cells = [
        c["id"]
        for c in doc["L2_r3r9_g_sweep"]["cells"]
        if c.get("wave") == wave and c.get("legal")
    ]
    return sorted(cells)


def next_todo(doc: dict, wave: int = 1) -> str | None:
    by_id = {c["id"]: c for c in doc["L2_r3r9_g_sweep"]["cells"]}
    for cid in wave_order(doc, wave):
        c = by_id.get(cid)
        if c and c.get("wave") == wave and c.get("status") == "todo":
            return cid
    return None


def score_offline(mode: str, path: str, G: int) -> dict:
    """Use cost_model score_paths for the cell's expand morph."""
    # Import cost model helpers
    import importlib.util

    spec = importlib.util.spec_from_file_location("cost_model", COST_MODEL)
    cm = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["cost_model"] = cm
    spec.loader.exec_module(cm)

    caps_path = ROOT / "target_caps_a5.calibrated.yaml"
    if not caps_path.exists():
        caps_path = ROOT / "target_caps_a5.partial.yaml"
    caps = cm.load_caps(caps_path)
    desc = describe_cell(mode, path, G)
    K = desc["K"]
    extra_vf = desc["extra_vf"]
    ranked = cm.score_group_expand(caps, K=K, extra_vf=extra_vf)
    # Quant/cast_back: fused reduce+bcast illegal when reciprocal/encode (or no reduce).
    illegal = {"oracle_vcgmax_bcast"}
    ranked = [p for p in ranked if p.name not in illegal]
    cost_name = desc["cost_path"]
    by = {p.name: p for p in ranked}
    cur = by[cost_name]
    best = ranked[0]
    return {
        "cost_path": cost_name,
        "score": cur.score,
        "best_path": best.name,
        "best_score": best.score,
        "ranking": [{"name": p.name, "score": p.score} for p in ranked[:5]],
        "extra_vf": extra_vf,
        "K": K,
    }


def try_compile(mode: str, path: str, G: int) -> tuple[bool | None, str]:
    if os.environ.get("WAVE1_TRY_COMPILE", "0") != "1":
        return None, "compile_not_requested"
    try:
        factory = build_expand_kernel(mode, path, G, m=64, n=256)
        # Instantiating triggers JIT; may fail without NPU adapter.
        _ = factory()
        return True, "compile_ok"
    except Exception as e:
        msg = f"{type(e).__name__}: {e}"
        if "npu" in msg.lower() or "torch_npu" in msg.lower() or "device string" in msg.lower():
            return None, f"skipped_no_npu:{msg[:200]}"
        return False, msg[:500]


def append_jsonl(row: dict) -> None:
    JSONL_PATH.parent.mkdir(parents=True, exist_ok=True)
    with JSONL_PATH.open("a") as f:
        f.write(json.dumps(row) + "\n")


def run_cell(cell_id: str, *, offline: bool = True) -> dict:
    mode, path, G = parse_cell_id(cell_id)
    desc = describe_cell(mode, path, G)
    scores = score_offline(mode, path, G)

    compile_ok, compile_msg = (None, "offline_only")
    if not offline:
        compile_ok, compile_msg = try_compile(mode, path, G)

    # Structural validation: builder imports and describe succeeds.
    structural_ok = True
    try:
        _ = build_expand_kernel(mode, path, G, m=64, n=256)
    except Exception as e:
        structural_ok = False
        compile_msg = f"builder_fail:{type(e).__name__}:{e}"

    npu = False
    try:
        import torch

        npu = hasattr(torch, "npu") and torch.npu.is_available()
    except Exception:
        npu = False

    if compile_ok is True and npu:
        status = "pass"
        correctness_ok = None  # would run on device
        measure_status = "pending_msprof"
    elif structural_ok and (compile_ok is not False):
        status = "offline_pass"
        correctness_ok = None
        measure_status = "skipped_no_npu"
    else:
        status = "fail"
        correctness_ok = False
        measure_status = "n/a"

    row = {
        "cell_id": cell_id,
        "benchmark_id": BENCHMARK_FOR_MODE[mode],
        "mode": mode,
        "path": path,
        "G": G,
        "dtype": "bf16",
        "compile_ok": compile_ok,
        "correctness_ok": correctness_ok,
        "elem_per_cyc": None,
        "cycles": None,
        "ex_ipc": None,
        "lsu_count": None,
        "slide_count": None,
        "source": "wave1_runner",
        "status": status,
        "measure_status": measure_status,
        "compile_msg": compile_msg,
        "structural_ok": structural_ok,
        "cost_model": scores,
        "desc": desc,
        "ts": time.time(),
    }

    doc = load_matrix()
    cell = find_cell(doc, cell_id)
    if cell is None:
        raise SystemExit(f"cell not in matrix: {cell_id}")
    cell["status"] = status
    cell["notes"] = (cell.get("notes") or "")
    if measure_status == "skipped_no_npu":
        note = "offline_pass: structural+cost; msprof skipped_no_npu"
        cell["notes"] = f"{cell['notes']}; {note}" if cell["notes"] else note
    cell["result"] = {
        "cost_path": scores["cost_path"],
        "score": scores["score"],
        "best_path": scores["best_path"],
        "measure_status": measure_status,
    }
    save_matrix(doc)
    append_jsonl(row)
    return row


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cell", type=str, default=None)
    ap.add_argument("--next", action="store_true")
    ap.add_argument("--wave", type=int, default=1, choices=[1, 2])
    ap.add_argument("--all-offline", action="store_true", help="Run all todo cells for --wave offline")
    ap.add_argument("--try-compile", action="store_true")
    args = ap.parse_args()

    if args.try_compile:
        os.environ["WAVE1_TRY_COMPILE"] = "1"

    doc = load_matrix()

    if args.all_offline:
        order = wave_order(doc, args.wave)
        todo = [
            cid
            for cid in order
            if find_cell(doc, cid) and find_cell(doc, cid).get("status") == "todo"
        ]
        print(f"running {len(todo)} offline wave-{args.wave} cells", flush=True)
        rc = 0
        for cid in todo:
            row = run_cell(cid, offline=True)
            print(
                f"[{row['status']}] {cid} cost={row['cost_model']['cost_path']}"
                f"@{row['cost_model']['score']} best={row['cost_model']['best_path']}",
                flush=True,
            )
            if row["status"] == "fail":
                rc = 1
        doc = load_matrix()
        left = sum(
            1
            for c in doc["L2_r3r9_g_sweep"]["cells"]
            if c.get("wave") == args.wave and c.get("status") == "todo"
        )
        done = sum(
            1
            for c in doc["L2_r3r9_g_sweep"]["cells"]
            if c.get("wave") == args.wave and c.get("status") != "todo"
        )
        print(f"wave{args.wave} done={done} todo={left}", flush=True)
        return rc

    if args.next:
        cid = next_todo(doc, args.wave)
        if not cid:
            print(f"no todo wave-{args.wave} cells", flush=True)
            return 0
        args.cell = cid

    if not args.cell:
        ap.error("need --cell, --next, or --all-offline")

    offline = os.environ.get("WAVE1_TRY_COMPILE", "0") != "1"
    row = run_cell(args.cell, offline=offline)
    print(json.dumps(row, indent=2))
    return 0 if row["status"] != "fail" else 1


if __name__ == "__main__":
    raise SystemExit(main())
