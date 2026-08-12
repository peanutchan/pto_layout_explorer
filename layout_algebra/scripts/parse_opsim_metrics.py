#!/usr/bin/env python3
"""Parse msprof op-simulator dumps → elem/cyc + EX-IPC for a wave-1 cell."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

VF_RE = re.compile(
    r"vf_execute_time:\s*(\d+),\s*vf_real_execute_time:\s*(\d+)"
)
RVECEX_RE = re.compile(r"\bRVECEX\s+:")
DURATION_RE = re.compile(
    r"^(core\d+\.veccore\d+)\s+([0-9.]+)\s+([0-9.]+)\s*$", re.MULTILINE
)


def find_opprof(out_dir: Path) -> Path:
    cands = sorted(out_dir.glob("OPPROF_*"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not cands:
        raise FileNotFoundError(f"no OPPROF_* under {out_dir}")
    return cands[0]


def parse_dumps(out_dir: Path, elems: int) -> dict:
    opprof = find_opprof(out_dir)
    dumps = sorted((opprof / "dump").glob("core*.veccore*.instr_log.dump"))
    if not dumps:
        dumps = sorted(opprof.glob("**/core*.veccore*.instr_log.dump"))

    total_vf_exec = 0
    total_vf_real = 0
    n_vf = 0
    rvecex = 0
    best_dump = None
    best_real = -1
    for dump in dumps:
        text = dump.read_text(encoding="utf-8", errors="replace")
        local_real = 0
        for m in VF_RE.finditer(text):
            total_vf_exec += int(m.group(1))
            real = int(m.group(2))
            total_vf_real += real
            local_real += real
            n_vf += 1
        rvecex += len(RVECEX_RE.findall(text))
        if local_real > best_real:
            best_real = local_real
            best_dump = str(dump)

    # msprof wall from stdout log if present
    wall_us = None
    for log in sorted(out_dir.glob("**/msprof.stdout.log")) + sorted(
        out_dir.glob("msprof.stdout.log")
    ):
        text = log.read_text(encoding="utf-8", errors="replace")
        for m in DURATION_RE.finditer(text):
            wall_us = max(wall_us or 0.0, float(m.group(2)))
        if wall_us is not None:
            break

    cycles = total_vf_real if total_vf_real > 0 else total_vf_exec
    elem_per_cyc = (elems / cycles) if cycles else None
    ex_ipc = (rvecex / total_vf_real) if total_vf_real else None
    # A5 vector clock ~1.65 GHz for wall estimate
    wall_cycles = (wall_us * 1.65e3) if wall_us is not None else None  # us * GHz = cycles? 
    # us * 1.65e9 / 1e6 = us * 1.65e3
    elem_per_cyc_wall = (elems / wall_cycles) if wall_cycles else None

    return {
        "opprof": str(opprof),
        "best_dump": best_dump,
        "n_vf": n_vf,
        "vf_execute_time_sum": total_vf_exec,
        "vf_real_execute_time_sum": total_vf_real,
        "cycles": cycles,
        "rvecex_lines": rvecex,
        "ex_ipc": ex_ipc,
        "elem_per_cyc": elem_per_cyc,
        "wall_us": wall_us,
        "elem_per_cyc_wall": elem_per_cyc_wall,
        "elems": elems,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--elems", type=int, required=True)
    ap.add_argument("--json-out", type=Path, default=None)
    args = ap.parse_args()
    metrics = parse_dumps(args.out_dir, args.elems)
    print(json.dumps(metrics, indent=2))
    if args.json_out:
        args.json_out.write_text(json.dumps(metrics, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
