"""Exact-path CA jobs: algebra layout plan → fatobj → opsim (not wave-1 proxy)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from . import compiler
from .pipeline import RUNS_DIR, preferred_expand_from_morphs, parse_algebra_ir

_JOBS: dict[str, dict[str, Any]] = {}
_LOCK = threading.Lock()

LAYOUT_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = LAYOUT_ROOT / "scripts"
EXACT_SCRIPT = SCRIPTS / "run_qvmi01_exact_ca.py"
LAUNCH_CPP = LAYOUT_ROOT / "explorer" / "manifests" / "Q-VMI-01_launch.cpp"


def get_job(job_id: str) -> dict[str, Any] | None:
    with _LOCK:
        j = _JOBS.get(job_id)
        return dict(j) if j else None


def start_exact_ca(
    *,
    pattern_id: str,
    vmi_source: str,
    algebra_ir: str | None = None,
    layout_plan_text: str | None = None,
    G: int = 8,
    dtype: str = "bf16",
    run_opsim: bool = True,
    seed: int = 0,
) -> dict[str, Any]:
    job_id = uuid.uuid4().hex[:12]
    job = {
        "job_id": job_id,
        "kind": "exact_ca",
        "status": "queued",
        "pattern_id": pattern_id,
        "created": time.time(),
        "run_opsim": run_opsim,
        "result": None,
        "error": None,
    }
    with _LOCK:
        _JOBS[job_id] = job
    t = threading.Thread(
        target=_run_exact_ca,
        args=(
            job_id,
            pattern_id,
            vmi_source,
            algebra_ir,
            layout_plan_text,
            G,
            dtype,
            run_opsim,
            seed,
        ),
        daemon=True,
    )
    t.start()
    return {"job_id": job_id, "status": "queued", "kind": "exact_ca"}


def _update(job_id: str, **kw: Any) -> None:
    with _LOCK:
        if job_id in _JOBS:
            _JOBS[job_id].update(kw)


def _run_exact_ca(
    job_id: str,
    pattern_id: str,
    vmi_source: str,
    algebra_ir: str | None,
    layout_plan_text: str | None,
    G: int,
    dtype: str,
    run_opsim: bool,
    seed: int,
) -> None:
    _update(job_id, status="running")
    out = RUNS_DIR / "exact_ca" / job_id
    out.mkdir(parents=True, exist_ok=True)
    try:
        if not os.environ.get("ASCEND_HOME_PATH"):
            raise RuntimeError(
                "ASCEND_HOME_PATH unset on server; source CANN setenv before "
                "starting the explorer to enable exact CA / camodel"
            )
        if not LAUNCH_CPP.exists():
            raise RuntimeError(f"missing launch stub: {LAUNCH_CPP}")
        if not EXACT_SCRIPT.exists():
            raise RuntimeError(f"missing exact CA script: {EXACT_SCRIPT}")

        path_id = None
        morphs: list[str] = []
        plan_text = layout_plan_text
        if algebra_ir:
            path_id, morphs = parse_algebra_ir(algebra_ir)
            preferred = preferred_expand_from_morphs(morphs)
            plan_text = compiler.morphs_to_layout_plan_text(
                morphs, preferred_expand=preferred, G=G, source="override"
            )
        if not plan_text:
            raise RuntimeError("exact CA requires algebra_ir or layout_plan_text")

        # 1) Full VPTO via compiler-owned override plan.
        emitted = compiler.emit_vpto(
            vmi_source,
            f"{pattern_id}__exact_{path_id or 'custom'}",
            layout_mode="override",
            layout_plan_text=plan_text,
        )
        if not emitted.get("ok"):
            raise RuntimeError(
                emitted.get("diagnostics") or "PTOAS override VPTO failed"
            )

        vmi_path = out / "input.pto"
        plan_path = out / "override.plan"
        vmi_path.write_text(vmi_source)
        plan_path.write_text(plan_text)
        (out / "compiler.vpto").write_text(emitted.get("vpto") or "")
        if emitted.get("assigned_vmi"):
            (out / "assigned.vmi").write_text(emitted["assigned_vmi"])
        if emitted.get("layout_plan"):
            (out / "layout_plan.txt").write_text(emitted["layout_plan"])

        # 2) Fatobj + link + optional opsim via exact CA helpers.
        sys.path.insert(0, str(SCRIPTS))
        from run_qvmi01_exact_ca import (  # type: ignore
            compile_lane,
            find_bisheng,
            find_ptoas,
            run_opsim as exact_run_opsim,
        )

        lane = {
            "id": "override_custom",
            "layout_mode": "override",
            "layout_plan": str(plan_path),
        }
        compiled = compile_lane(
            ptoas=find_ptoas(),
            bisheng=find_bisheng(),
            vmi=vmi_path,
            out_dir=out / "lane",
            lane=lane,
        )
        if not compiled.get("compile_ok"):
            raise RuntimeError(
                compiled.get("diagnostics") or "exact fatobj compile failed"
            )

        corr: dict[str, Any] | None = None
        metrics: dict[str, Any] | None = None
        if run_opsim:
            opsim = exact_run_opsim(Path(compiled["so"]), out / "lane")
            corr = {"correctness_ok": bool(opsim.get("correctness_ok"))}
            metrics = opsim.get("metrics") or {}
            (out / "opsim.json").write_text(json.dumps(opsim, indent=2))
        else:
            corr = {"correctness_ok": None, "note": "opsim not requested"}

        result = {
            "job_id": job_id,
            "kind": "exact_ca",
            "pattern_id": pattern_id,
            "path_id": path_id or "custom",
            "morphs": morphs,
            "layout_plan": plan_text,
            "compile_ok": True,
            "correctness_ok": corr.get("correctness_ok"),
            "has_e2b": "E2B" in (emitted.get("vpto") or ""),
            "has_vselr": "vselr" in (emitted.get("vpto") or ""),
            "vpto": emitted.get("vpto"),
            "assigned_vmi": emitted.get("assigned_vmi"),
            "vmi_vpto_trace": emitted.get("vmi_vpto_trace"),
            "inferred_morphs": emitted.get("inferred_morphs") or [],
            "fatobj": compiled.get("fatobj"),
            "so": compiled.get("so"),
            "cycles": (metrics or {}).get("cycles"),
            "elem_per_cyc": (metrics or {}).get("elem_per_cyc"),
            "ex_ipc": (metrics or {}).get("ex_ipc"),
            "metrics": metrics,
            "outdir": str(out),
            "proven": bool(compiled.get("compile_ok") and corr.get("correctness_ok")),
            "source": "exact_fatobj_ca",
        }
        (out / "result.json").write_text(json.dumps(result, indent=2))
        _update(job_id, status="done", result=result)
    except Exception as e:
        (out / "error.txt").write_text(str(e))
        _update(job_id, status="error", error=str(e))
