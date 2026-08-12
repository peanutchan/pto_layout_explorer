#!/usr/bin/env python3
"""CLI twin for the VF Layout Algebra Explorer pipeline."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server import ca_jobs, pipeline  # noqa: E402


def cmd_templates(_: argparse.Namespace) -> int:
    print(json.dumps(pipeline.list_templates(), indent=2))
    return 0


def cmd_analyze(args: argparse.Namespace) -> int:
    vmi = Path(args.vmi).read_text() if args.vmi else None
    out = pipeline.analyze(
        pattern_id=args.pattern,
        vmi_source=vmi,
        m=args.m,
        n=args.n,
        G=args.G,
        dtype=args.dtype,
    )
    print(json.dumps(out, indent=2))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    if args.morphs:
        d = pipeline.validate_morphs(args.morphs, G=args.G or 8, dtype=args.dtype or "f32")
        print(json.dumps({"ok": d.ok, "errors": d.errors, "warnings": d.warnings}, indent=2))
        return 0 if d.ok else 2
    out = pipeline.validate_path(args.pattern, args.path)
    print(json.dumps(out, indent=2))
    return 0 if out.get("ok") else 2


def cmd_lower(args: argparse.Namespace) -> int:
    out = pipeline.lower_path(args.pattern, args.path)
    print(json.dumps(out, indent=2))
    return 0


def cmd_ca(args: argparse.Namespace) -> int:
    vmi = Path(args.vmi).read_text() if args.vmi else None
    job = ca_jobs.start_compile_ca(
        pattern_id=args.pattern,
        path_id=args.path,
        vmi_source=vmi,
        m=args.m,
        n=args.n,
        G=args.G,
        dtype=args.dtype,
        run_opsim=args.opsim,
    )
    jid = job["job_id"]
    print(f"job {jid} queued", file=sys.stderr)
    while True:
        st = ca_jobs.get_job(jid)
        assert st
        if st["status"] in ("done", "error"):
            print(json.dumps(st, indent=2))
            return 0 if st["status"] == "done" else 1
        time.sleep(0.2)


def cmd_proof(args: argparse.Namespace) -> int:
    """Phase 1.5: build or print CA proof table."""
    script = ROOT.parent / "scripts" / "explorer_ca_proof.py"
    if args.refresh:
        import subprocess

        cmd = [sys.executable, str(script)]
        if args.rerun:
            cmd.append("--rerun")
        proc = subprocess.run(cmd, cwd=str(script.parent))
        return proc.returncode
    rows = []
    for tmpl in pipeline.list_templates():
        if args.pattern and tmpl["id"] != args.pattern:
            continue
        analysis = pipeline.analyze(pattern_id=tmpl["id"])
        for path in analysis["pattern"]["paths"]:
            rows.append({"path": path["id"], **(path.get("ca_proof") or {})})
    print(json.dumps({"rows": rows, "n": len(rows)}, indent=2))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="vmi-explorer", description="VF layout algebra explorer CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("templates", help="list gallery")
    p.set_defaults(func=cmd_templates)

    p = sub.add_parser("analyze", help="legal paths + cost + default slots")
    p.add_argument("--pattern", required=True)
    p.add_argument("--vmi", help="optional VMI text file")
    p.add_argument("--m", type=int, default=8)
    p.add_argument("--n", type=int, default=256)
    p.add_argument("--G", type=int, default=None)
    p.add_argument("--dtype", default=None)
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("validate", help="validate morphs / path")
    p.add_argument("--pattern", required=True)
    p.add_argument("--path", default=None)
    p.add_argument("--morphs", nargs="*", default=None)
    p.add_argument("--G", type=int, default=None)
    p.add_argument("--dtype", default=None)
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("lower", help="catalog MI sketch for a path")
    p.add_argument("--pattern", required=True)
    p.add_argument("--path", required=True)
    p.set_defaults(func=cmd_lower)

    p = sub.add_parser("ca", help="compile/dump job (ptoas_current or catalog path)")
    p.add_argument("--pattern", required=True)
    p.add_argument("--path", default="ptoas_current")
    p.add_argument("--vmi", default=None)
    p.add_argument("--m", type=int, default=8)
    p.add_argument("--n", type=int, default=256)
    p.add_argument("--G", type=int, default=None)
    p.add_argument("--dtype", default=None)
    p.add_argument("--opsim", action="store_true", help="also run wave1 opsim when mapped")
    p.set_defaults(func=cmd_ca)

    p = sub.add_parser("proof", help="Phase 1.5 CA proof table (cached opsim evidence)")
    p.add_argument("--pattern", default=None)
    p.add_argument("--refresh", action="store_true", help="rewrite heatmaps/explorer_ca_proof.*")
    p.add_argument("--rerun", action="store_true", help="with --refresh, re-run opsim cells")
    p.set_defaults(func=cmd_proof)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
