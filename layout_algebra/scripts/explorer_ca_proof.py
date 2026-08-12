#!/usr/bin/env python3
"""Phase 1.5 — build explorer CA proof regression table (evidence-first gate).

Reads gallery patterns + on-disk wave-1 opsim metrics / critical summary.
Does not re-run opsim unless --rerun is passed.

Output:
  heatmaps/explorer_ca_proof.json
  heatmaps/explorer_ca_proof.md
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPLORER = ROOT / "explorer"
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(EXPLORER))

from server import ca_map, pipeline  # noqa: E402


def collect_rows() -> list[dict]:
    rows: list[dict] = []
    for tmpl in pipeline.list_templates():
        pid = tmpl["id"]
        analysis = pipeline.analyze(pattern_id=pid)
        pattern = analysis["pattern"]
        for path in pattern["paths"]:
            proof = ca_map.lookup_ca_proof(pid, path["id"])
            rows.append(
                {
                    "pattern_id": pid,
                    "path_id": path["id"],
                    "label": path.get("label"),
                    "status_catalog": path.get("status"),
                    "morphs": path.get("morphs", []),
                    "cost_hint": path.get("cost_hint"),
                    "cost_model_score": path.get("cost_model_score"),
                    "wave1_cell": proof.get("wave1_cell"),
                    "ca_status": proof.get("status"),
                    "proven": proof.get("proven"),
                    "compile_ok": proof.get("compile_ok"),
                    "correctness_ok": proof.get("correctness_ok"),
                    "cycles": (proof.get("metrics") or {}).get("cycles"),
                    "elem_per_cyc": (proof.get("metrics") or {}).get("elem_per_cyc"),
                    "ex_ipc": (proof.get("metrics") or {}).get("ex_ipc"),
                    "metrics_source": (proof.get("metrics") or {}).get("source"),
                    "note": proof.get("note"),
                    "template_pto": (EXPLORER / "templates" / f"{pid}.pto").exists(),
                }
            )
    return rows


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    proven = sum(1 for r in rows if r["proven"])
    mapped = sum(1 for r in rows if r["wave1_cell"])
    unmapped = sum(1 for r in rows if r["ca_status"] == "unmapped")
    blocked = sum(1 for r in rows if r["ca_status"] == "ca_blocked")
    baseline = sum(1 for r in rows if r["path_id"] == "ptoas_current")
    emit_ok = sum(1 for r in rows if r["template_pto"] and r["path_id"] == "ptoas_current")
    return {
        "n_rows": n,
        "n_proven": proven,
        "n_mapped_wave1": mapped,
        "n_unmapped": unmapped,
        "n_ca_blocked": blocked,
        "n_ptoas_current": baseline,
        "n_ptoas_current_with_template": emit_ok,
        "gate": "accept path iff Legal ∧ compile_ok ∧ correctness_ok ∧ metrics",
        "ts": datetime.now(timezone.utc).isoformat(),
    }


def to_markdown(rows: list[dict], summary: dict) -> str:
    lines = [
        "# Explorer CA proof table (Phase 1.5)",
        "",
        f"Generated: `{summary['ts']}`",
        "",
        f"- rows: **{summary['n_rows']}** · proven: **{summary['n_proven']}** · "
        f"wave1-mapped: **{summary['n_mapped_wave1']}** · unmapped: **{summary['n_unmapped']}** · "
        f"blocked: **{summary['n_ca_blocked']}**",
        f"- gate: `{summary['gate']}`",
        "",
        "| Pattern | Path | Catalog | Wave-1 cell | compile | correct | cycles | elem/cyc | ex_ipc | CA status |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            "| {pattern_id} | {path_id} | {status_catalog} | {wave1_cell} | {compile_ok} | "
            "{correctness_ok} | {cycles} | {elem_per_cyc} | {ex_ipc} | {ca_status} |".format(
                pattern_id=r["pattern_id"],
                path_id=r["path_id"],
                status_catalog=r["status_catalog"],
                wave1_cell=r["wave1_cell"] or "—",
                compile_ok=_fmt(r["compile_ok"]),
                correctness_ok=_fmt(r["correctness_ok"]),
                cycles=_fmt(r["cycles"]),
                elem_per_cyc=_fmt_float(r["elem_per_cyc"]),
                ex_ipc=_fmt_float(r["ex_ipc"]),
                ca_status=r["ca_status"],
            )
        )
    lines.extend(
        [
            "",
            "## Legend",
            "",
            "- **proven** — wave-1 factory compiled, correctness passed, opsim metrics on disk",
            "- **mapped_unmeasured** — factory exists but no `metrics.json` yet",
            "- **unmapped** — catalog path with no wave-1 cell (theory only)",
            "- **ca_blocked** — missing_lowering / proposed HW",
            "- **baseline_emit_only** — `ptoas_current` dump lane (not a morph path)",
            "",
        ]
    )
    return "\n".join(lines)


def _fmt(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "yes" if v else "no"
    return str(v)


def _fmt_float(v) -> str:
    if v is None:
        return "—"
    try:
        return f"{float(v):.4g}"
    except (TypeError, ValueError):
        return str(v)


def rerun_mapped(rows: list[dict], m: int, n: int) -> None:
    ca_sh = SCRIPTS / "run_wave1_ca.sh"
    cells = sorted({r["wave1_cell"] for r in rows if r["wave1_cell"]})
    for cell in cells:
        print(f"[rerun] {cell}", flush=True)
        subprocess.run(
            ["bash", str(ca_sh), "--cell", cell, "--m", str(m), "--n", str(n)],
            check=False,
            cwd=str(SCRIPTS),
        )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--rerun", action="store_true", help="re-run opsim for mapped cells")
    ap.add_argument("--m", type=int, default=8)
    ap.add_argument("--n", type=int, default=256)
    ap.add_argument(
        "--out-json",
        type=Path,
        default=ROOT / "heatmaps" / "explorer_ca_proof.json",
    )
    ap.add_argument(
        "--out-md",
        type=Path,
        default=ROOT / "heatmaps" / "explorer_ca_proof.md",
    )
    args = ap.parse_args()

    rows = collect_rows()
    if args.rerun:
        rerun_mapped(rows, args.m, args.n)
        rows = collect_rows()

    summary = summarize(rows)
    payload = {"summary": summary, "rows": rows}
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(payload, indent=2))
    args.out_md.write_text(to_markdown(rows, summary))
    print(json.dumps(summary, indent=2))
    print(f"wrote {args.out_json}")
    print(f"wrote {args.out_md}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
