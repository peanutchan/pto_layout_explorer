"""Async compile / CA jobs for the explorer (ptoas dump + optional opsim)."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from . import anchors, ca_map, compiler
from .pipeline import (
    RUNS_DIR,
    find_ptoas_bin,
    get_pattern,
    infer_morphs_from_ir,
    inject_ptoas_current,
    lower_path,
    preferred_expand_from_morphs,
    render_algebra_ir,
    roundtrip_algebra,
    validate_path,
    _resolve_path,
)

_JOBS: dict[str, dict[str, Any]] = {}
_LOCK = threading.Lock()


def _job_dir(job_id: str) -> Path:
    d = RUNS_DIR / job_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_job(job_id: str) -> dict[str, Any] | None:
    with _LOCK:
        j = _JOBS.get(job_id)
        return dict(j) if j else None


def list_jobs(limit: int = 20) -> list[dict[str, Any]]:
    with _LOCK:
        items = sorted(_JOBS.values(), key=lambda x: x.get("created", 0), reverse=True)
        return [dict(x) for x in items[:limit]]


def start_compile_ca(
    pattern_id: str,
    path_id: str,
    vmi_source: str | None = None,
    m: int = 8,
    n: int = 256,
    G: int | None = None,
    dtype: str | None = None,
    run_opsim: bool = False,
) -> dict[str, Any]:
    job_id = uuid.uuid4().hex[:12]
    job = {
        "job_id": job_id,
        "status": "queued",
        "pattern_id": pattern_id,
        "path_id": path_id,
        "created": time.time(),
        "vars": {"m": m, "n": n, "G": G, "dtype": dtype},
        "run_opsim": run_opsim,
        "result": None,
        "error": None,
    }
    with _LOCK:
        _JOBS[job_id] = job

    t = threading.Thread(
        target=_run_job,
        args=(job_id, pattern_id, path_id, vmi_source, m, n, G, dtype, run_opsim),
        daemon=True,
    )
    t.start()
    return {"job_id": job_id, "status": "queued"}


def start_batch(
    pattern_id: str,
    path_ids: list[str],
    vmi_source: str | None = None,
    m: int = 8,
    n: int = 256,
    G: int | None = None,
    dtype: str | None = None,
    run_opsim: bool = False,
) -> dict[str, Any]:
    jobs = [
        start_compile_ca(pattern_id, pid, vmi_source, m, n, G, dtype, run_opsim)
        for pid in path_ids
    ]
    batch_id = uuid.uuid4().hex[:10]
    return {"batch_id": batch_id, "jobs": jobs}


def _update(job_id: str, **kw: Any) -> None:
    with _LOCK:
        if job_id in _JOBS:
            _JOBS[job_id].update(kw)


def _run_job(
    job_id: str,
    pattern_id: str,
    path_id: str,
    vmi_source: str | None,
    m: int,
    n: int,
    G: int | None,
    dtype: str | None,
    run_opsim: bool,
) -> None:
    _update(job_id, status="running")
    out = _job_dir(job_id)
    try:
        pattern = inject_ptoas_current(
            get_pattern(pattern_id) or {"id": pattern_id, "paths": [], "G": G or 8}
        )
        vmi = vmi_source or pattern.get("vmi_source") or pattern.get("logical_ir") or ""
        # Online-inferred / auto paths are not in gallery JSON — resolve via VMI.
        if path_id == "ptoas_current":
            path = next(
                (p for p in pattern.get("paths", []) if p["id"] == path_id), None
            )
        else:
            try:
                pattern, path = _resolve_path(
                    pattern_id,
                    path_id,
                    vmi_source=vmi,
                    G=G,
                    dtype=dtype,
                )
            except KeyError as exc:
                raise KeyError(f"unknown path {path_id}") from exc

        val = (
            validate_path(pattern_id, path_id, vmi_source=vmi, G=G, dtype=dtype)
            if path_id != "ptoas_current"
            else {"ok": True, "errors": [], "warnings": []}
        )
        if path_id != "ptoas_current" and not val.get("ok", True):
            (out / "validate.json").write_text(json.dumps(val, indent=2))

        intent_sketch = path.get("mi_ir") if path else None
        declared_morphs = path.get("morphs") if path else []

        vmi_path = out / "input.vmi.txt"
        header = (
            f"// explorer job {job_id}\n"
            f"// pattern={pattern_id} path={path_id}\n"
            f"// vars m={m} n={n} G={G or pattern.get('G')} dtype={dtype or pattern.get('dtype')}\n"
            f"// LAYER: intent sketch ≠ compiler VPTO (see mi_sketch.mlir vs *.vpto)\n"
        )
        if path_id != "ptoas_current" and path:
            header += "// morphs: " + " -> ".join(declared_morphs) + "\n"
            header += "// catalog INTENT MI sketch → mi_sketch.mlir\n"
            (out / "mi_sketch.mlir").write_text(intent_sketch or "")
            (out / "morphs.json").write_text(json.dumps(declared_morphs, indent=2))
        vmi_path.write_text(header + "\n" + vmi)

        ptoas = find_ptoas_bin()
        vpto_text = None
        ptoas_error = None
        inferred: list[str] = []
        roundtrip: dict[str, Any] | None = None
        assigned_vmi = None
        layout_plan = None

        if path_id == "ptoas_current":
            emitted = compiler.emit_vpto(
                vmi, pattern_id, layout_mode="legacy"
            )
            if emitted.get("ok"):
                vpto_text = emitted.get("vpto") or ""
                inferred = emitted.get("inferred_morphs") or []
            else:
                ptoas_error = emitted.get("diagnostics") or "legacy emit failed"
        elif path and declared_morphs:
            algebra = path.get("algebra_ir") or render_algebra_ir(
                pattern_id, path_id, declared_morphs
            )
            emitted = compiler.compile_algebra_vpto(
                vmi,
                algebra,
                pattern_id,
                G=int(G or pattern.get("G") or 8),
                dtype=str(dtype or pattern.get("dtype") or "f32"),
            )
            if emitted.get("ok") and emitted.get("compiled"):
                vpto_text = emitted.get("vpto") or ""
                inferred = emitted.get("inferred_morphs") or []
                roundtrip = emitted.get("roundtrip")
                assigned_vmi = emitted.get("assigned_vmi")
                layout_plan = emitted.get("layout_plan") or emitted.get(
                    "layout_plan_text"
                )
                (out / "compiler.vpto").write_text(vpto_text)
                if layout_plan:
                    (out / "layout_plan.txt").write_text(layout_plan)
                if assigned_vmi:
                    (out / "assigned.vmi").write_text(assigned_vmi)
                if roundtrip:
                    (out / "roundtrip.json").write_text(
                        json.dumps(roundtrip, indent=2)
                    )
            else:
                ptoas_error = (
                    emitted.get("diagnostics")
                    or "\n".join(emitted.get("errors") or [])
                    or "algebra→PTOAS compile failed"
                )
        else:
            ptoas_error = "no morphs/path to compile"

        # Keep wave-1 metrics as historical evidence only.
        _ = preferred_expand_from_morphs
        _ = ptoas
        _ = lower_path

        ca_proof = ca_map.lookup_ca_proof(
            pattern_id, path_id, morphs=list(declared_morphs or [])
        )
        metrics: dict[str, Any] | None
        if run_opsim:
            metrics = _try_opsim(pattern_id, path_id, out, m, n)
            # refresh proof after opsim
            ca_proof = ca_map.lookup_ca_proof(
                pattern_id, path_id, morphs=list(declared_morphs or [])
            )
        elif ca_proof.get("metrics"):
            metrics = {
                **ca_proof["metrics"],
                "compile_ok": ca_proof.get("compile_ok"),
                "correctness_ok": ca_proof.get("correctness_ok"),
                "proven": ca_proof.get("proven"),
                "ca_status": ca_proof.get("status"),
            }
        elif path and path.get("cost_hint") is not None:
            metrics = {
                "source": "catalog_cost_hint",
                "cost_hint": path.get("cost_hint"),
                "cost_note": path.get("cost_note"),
                "cycles": path.get("cost_hint") if path_id != "ptoas_current" else None,
                "elem_per_cyc": None,
                "ex_ipc": None,
                "proven": False,
                "note": "soft cost only — not CA-proven",
            }
        else:
            metrics = {
                "source": "none",
                "proven": False,
                "ca_status": ca_proof.get("status"),
                "note": ca_proof.get("note"),
            }

        result = {
            "job_id": job_id,
            "pattern_id": pattern_id,
            "path_id": path_id,
            "outdir": str(out),
            "vmi_path": str(vmi_path),
            "layers": {
                "intent_mi_sketch": intent_sketch,
                "declared_morphs": declared_morphs,
                "compiler_vpto": vpto_text,
                "assigned_vmi": assigned_vmi,
                "layout_plan": layout_plan,
                "inferred_morphs": inferred,
                "ca_metrics": metrics,
            },
            "inferred_morphs": inferred,
            "roundtrip": roundtrip,
            "vpto_available": vpto_text is not None,
            "vpto": vpto_text,
            "vpto_preview": vpto_text,
            "assigned_vmi": assigned_vmi,
            "layout_plan": layout_plan,
            "vmi_vpto_trace": (
                anchors.correlate_assigned_to_vpto(assigned_vmi, vpto_text)
                if assigned_vmi and vpto_text
                else None
            ),
            "ptoas_bin": str(find_ptoas_bin()) if find_ptoas_bin() else None,
            "ptoas_error": ptoas_error,
            "validate": val,
            "metrics": metrics,
            "ca_proof": ca_proof,
            "mi_sketch": intent_sketch,
            "intent_mi_sketch": intent_sketch,
            "morphs": declared_morphs or inferred,
            "compiler_input_kind": (
                "legacy"
                if path_id == "ptoas_current"
                else "ptoas-layout-plan-override"
            ),
        }
        (out / "result.json").write_text(json.dumps(result, indent=2))
        _update(job_id, status="done", result=result)
    except Exception as e:
        _update(job_id, status="error", error=str(e))
        (out / "error.txt").write_text(str(e))


def _try_opsim(pattern_id: str, path_id: str, out: Path, m: int, n: int) -> dict[str, Any] | None:
    """Invoke wave1 CA for known cells; prefer existing metrics when present."""
    cell = ca_map.wave1_cell(pattern_id, path_id)
    if not cell:
        return {
            "source": "opsim_skipped",
            "reason": f"no wave1 cell mapping for {pattern_id}/{path_id}",
            "proven": False,
        }

    cached = ca_map.load_cell_metrics(cell)
    ca_sh = Path(__file__).resolve().parents[2] / "scripts" / "run_wave1_ca.sh"
    if not ca_sh.exists():
        if cached:
            cached["compile_ok"] = True
            cached["note"] = "cached metrics; run_wave1_ca.sh missing so not re-run"
            return cached
        return {"source": "opsim_skipped", "reason": "run_wave1_ca.sh missing"}

    env = os.environ.copy()
    cmd = ["bash", str(ca_sh), "--cell", cell, "--m", str(m), "--n", str(n)]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=600,
            cwd=str(ca_sh.parent),
            env=env,
        )
        (out / "opsim_stdout.txt").write_text(proc.stdout or "")
        (out / "opsim_stderr.txt").write_text(proc.stderr or "")
        metrics_path = ca_sh.parent.parent / "heatmaps" / "opsim" / cell / "metrics.json"
        if metrics_path.exists():
            data = json.loads(metrics_path.read_text())
            data["source"] = "wave1_opsim"
            data["cell"] = cell
            data["returncode"] = proc.returncode
            proof = ca_map.lookup_ca_proof(pattern_id, path_id)
            data["compile_ok"] = proof.get("compile_ok", proc.returncode == 0)
            data["correctness_ok"] = proof.get("correctness_ok")
            data["proven"] = proof.get("proven")
            return data
        if cached:
            cached["returncode"] = proc.returncode
            cached["note"] = "re-run did not refresh metrics.json; using cache"
            return cached
        return {
            "source": "wave1_opsim",
            "cell": cell,
            "returncode": proc.returncode,
            "note": "metrics.json not found; see opsim_stdout.txt",
            "proven": False,
        }
    except Exception as e:
        if cached:
            cached["opsim_error"] = str(e)
            cached["note"] = "opsim failed; returning cached metrics"
            return cached
        return {"source": "opsim_error", "error": str(e), "proven": False}
