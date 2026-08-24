"""FastAPI backend for Layout Algebra / VF Explorer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import anchors, auth, ca_jobs, compiler, corpus_tags, dsl_compiler, exact_ca_jobs, inference_lab, pipeline

ROOT = Path(__file__).resolve().parents[1]

app = FastAPI(title="VF Layout Algebra Explorer", version="0.1.0")
app.add_middleware(auth.BasicAuthMiddleware)


class AnalyzeBody(BaseModel):
    pattern_id: str | None = None
    vmi_source: str | None = None
    m: int = 8
    n: int = 256
    G: int | None = None
    dtype: str | None = None
    infer_paths: bool = True
    compile_candidates: bool = False


class CompileDSLBody(BaseModel):
    pattern_id: str = "custom"
    dsl_source: str


class EnumerateBody(BaseModel):
    vmi_source: str
    pattern_id: str = "custom"
    G: int | None = None
    dtype: str | None = None


class CompileCandidatesBody(BaseModel):
    pattern_id: str = "custom"
    vmi_source: str
    path_ids: list[str] | None = None
    G: int = 8
    dtype: str = "f32"


class ValidateBody(BaseModel):
    pattern_id: str
    path_id: str | None = None
    morphs: list[str] | None = None
    algebra_ir: str | None = None
    vmi_source: str | None = None
    G: int | None = None
    dtype: str | None = None


class LowerBody(BaseModel):
    pattern_id: str
    path_id: str | None = None
    algebra_ir: str | None = None
    G: int | None = None
    dtype: str | None = None


class EmitVPTOBody(BaseModel):
    pattern_id: str = "custom"
    vmi_source: str
    preferred_expand: str | None = None
    path_id: str | None = None


class CompileAlgebraBody(BaseModel):
    pattern_id: str = "custom"
    vmi_source: str
    algebra_ir: str
    G: int = 8
    dtype: str = "f32"
    dsl_source: str | None = None
    dsl_provenance: dict[str, Any] | None = None


class DualPathBody(BaseModel):
    pattern_id: str = "custom"
    vmi_source: str
    plan_mode: str = "auto"  # auto | override
    layout_plan_text: str | None = None
    algebra_ir: str | None = None
    G: int = 8
    dtype: str = "f32"


class ExactCaBody(BaseModel):
    pattern_id: str = "custom"
    vmi_source: str
    algebra_ir: str | None = None
    layout_plan_text: str | None = None
    G: int = 8
    dtype: str = "bf16"
    run_opsim: bool = True
    seed: int = 0


class CompileBody(BaseModel):
    pattern_id: str
    path_id: str = "ptoas_current"
    vmi_source: str | None = None
    m: int = 8
    n: int = 256
    G: int | None = None
    dtype: str | None = None
    run_opsim: bool = False


class BatchBody(BaseModel):
    pattern_id: str
    path_ids: list[str] = Field(default_factory=lambda: ["ptoas_current"])
    vmi_source: str | None = None
    m: int = 8
    n: int = 256
    G: int | None = None
    dtype: str | None = None
    run_opsim: bool = False


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "ptoas": str(pipeline.find_ptoas_bin()) if pipeline.find_ptoas_bin() else None,
        "patterns": pipeline.PATTERNS_PATH.exists(),
        **auth.auth_status_payload(),
    }


@app.get("/api/corpus")
def corpus() -> dict[str, Any]:
    """Seeded Corpus / Groups tags (31 live demos + gallery extras)."""
    return corpus_tags.corpus_payload()


@app.get("/corpus_tags.json")
def corpus_tags_file() -> FileResponse:
    return FileResponse(corpus_tags.CORPUS_TAGS_PATH)


@app.get("/api/templates")
def templates() -> dict[str, Any]:
    rows = pipeline.list_templates()
    demos = [t for t in rows if t.get("corpus") == "pto_vmi_demo"]
    gallery = [t for t in rows if t.get("corpus") == "gallery"]
    l0 = [t for t in rows if t.get("l0_locked")]
    return {
        "templates": rows,
        "corpus": "pto_vmi_demo+gallery+l0",
        "corpus_count": len(rows),
        "demo_count": len(demos),
        "gallery_count": len(gallery),
        "l0_count": len(l0),
        "corpus_note": (
            "Lok's 31 demo is pto-vmi docs/demo_kernels.md (31 families), "
            "resolved from PTO_VMI_ROOT/dsl/<Family>/. L0 locked IDs stay a "
            f"separate group. Picker = {len(demos)} pto-vmi demos + "
            f"{len(gallery)} gallery fixtures + {len([t for t in rows if t.get('corpus') == 'l0_locked'])} "
            "L0-only rows. No invented IDs."
        ),
    }


@app.get("/api/templates/{pattern_id}")
def template_detail(pattern_id: str) -> dict[str, Any]:
    try:
        return pipeline.analyze(pattern_id=pattern_id)
    except KeyError as e:
        raise HTTPException(404, str(e)) from e


@app.post("/api/compile_dsl")
def compile_dsl(body: CompileDSLBody) -> dict[str, Any]:
    """Editable PTO DSL Python → generated unified pto.vmi MLIR."""
    try:
        return dsl_compiler.compile_dsl_to_vmi(body.dsl_source)
    except dsl_compiler.DSLValidationError as exc:
        return {
            "ok": False,
            "compiled": False,
            "diagnostics": str(exc),
        }


@app.post("/api/analyze")
def analyze(body: AnalyzeBody) -> dict[str, Any]:
    try:
        return pipeline.analyze(
            pattern_id=body.pattern_id,
            vmi_source=body.vmi_source,
            m=body.m,
            n=body.n,
            G=body.G,
            dtype=body.dtype,
            infer_paths=body.infer_paths,
            compile_candidates=body.compile_candidates,
        )
    except KeyError as e:
        raise HTTPException(404, str(e)) from e


@app.post("/api/enumerate")
def enumerate_paths(body: EnumerateBody) -> dict[str, Any]:
    """VMI-only → online Legal morph candidates (no gallery path list)."""
    from .enumerate import enumerate_candidates

    return enumerate_candidates(
        body.vmi_source,
        G=body.G,
        dtype=body.dtype,
        pattern_id=body.pattern_id,
    )


@app.post("/api/auto_infer")
def auto_infer(body: EnumerateBody) -> dict[str, Any]:
    """VMI → Legal residency witnesses → TargetCaps argmin → champion plan."""
    from .auto_infer import auto_infer_layout

    return auto_infer_layout(
        body.vmi_source,
        G=body.G,
        dtype=body.dtype,
        pattern_id=body.pattern_id,
    )


@app.post("/api/inference_lab")
def inference_lab_view(body: EnumerateBody) -> dict[str, Any]:
    """Legal tree + rooftop + residual (Q-VMI-01 specialized; others generic)."""
    vmi = body.vmi_source
    if not vmi.strip() and body.pattern_id:
        pattern = pipeline.get_pattern(body.pattern_id)
        if pattern:
            pattern = pipeline.inject_ptoas_current(pattern)
            vmi = pattern.get("vmi_source") or pattern.get("logical_ir") or ""
    return inference_lab.build_inference_lab(
        vmi,
        pattern_id=body.pattern_id,
        G=body.G,
        dtype=body.dtype,
    )


@app.post("/api/compile_candidates")
def compile_candidates(body: CompileCandidatesBody) -> dict[str, Any]:
    """Compile inferred (or selected) algebra candidates through PTOAS before CA."""
    from .enumerate import enumerate_candidates

    inferred = enumerate_candidates(
        body.vmi_source,
        G=body.G,
        dtype=body.dtype,
        pattern_id=body.pattern_id,
    )
    want = set(body.path_ids) if body.path_ids else None
    results: dict[str, Any] = {}
    for path in inferred["paths"]:
        if want is not None and path["id"] not in want:
            continue
        algebra = pipeline.render_algebra_ir(
            body.pattern_id, path["id"], path.get("morphs") or []
        )
        results[path["id"]] = compiler.compile_algebra_vpto(
            body.vmi_source,
            algebra,
            body.pattern_id,
            G=body.G,
            dtype=body.dtype,
        )
    return {
        "facts": inferred["facts"],
        "layout_space": inferred["layout_space"],
        "results": results,
        "n_ok": sum(1 for r in results.values() if r.get("ok") and r.get("compiled")),
        "n_total": len(results),
    }

@app.post("/api/validate")
def validate(body: ValidateBody) -> dict[str, Any]:
    if body.algebra_ir is not None:
        result = pipeline.validate_algebra_ir(
            body.algebra_ir, G=body.G or 8, dtype=body.dtype or "f32"
        )
    elif body.morphs is not None:
        d = pipeline.validate_morphs(
            body.morphs, G=body.G or 8, dtype=body.dtype or "f32"
        )
        result = {"ok": d.ok, "errors": d.errors, "warnings": d.warnings}
    elif body.path_id:
        result = pipeline.validate_path(
            body.pattern_id,
            body.path_id,
            vmi_source=body.vmi_source,
            G=body.G,
            dtype=body.dtype,
        )
    else:
        raise HTTPException(400, "path_id or morphs required")

    morphs = body.morphs
    if morphs is None and body.algebra_ir:
        _, morphs = pipeline.parse_algebra_ir(body.algebra_ir)
    if morphs is None and body.path_id:
        try:
            _, path = pipeline._resolve_path(body.pattern_id, body.path_id)
            morphs = path.get("morphs") or []
        except Exception:
            morphs = []
    if body.vmi_source is not None and morphs is not None:
        result["correlation"] = anchors.correlate_algebra_to_vmi(
            body.vmi_source, morphs, G=body.G or 8
        )
    return result


@app.post("/api/correlate")
def correlate(body: CompileAlgebraBody) -> dict[str, Any]:
    """Map layout.algebra morphs onto concrete lines in the VMI module."""
    _, morphs = pipeline.parse_algebra_ir(body.algebra_ir)
    correlation = anchors.correlate_algebra_to_vmi(
        body.vmi_source, morphs, G=body.G, facts=None
    )
    dsl_provenance = body.dsl_provenance
    if dsl_provenance is None and body.dsl_source:
        try:
            dsl_provenance = dsl_compiler.correlate_dsl_to_vmi(
                body.dsl_source, body.vmi_source
            )
        except dsl_compiler.DSLValidationError:
            dsl_provenance = None
    return anchors.attach_dsl_provenance(correlation, dsl_provenance)


@app.post("/api/lower")
def lower(body: LowerBody) -> dict[str, Any]:
    if body.algebra_ir is not None:
        return pipeline.validate_algebra_ir(
            body.algebra_ir, G=body.G or 8, dtype=body.dtype or "f32"
        )
    if not body.path_id:
        raise HTTPException(400, "path_id or algebra_ir required")
    try:
        return pipeline.lower_path(body.pattern_id, body.path_id)
    except KeyError as e:
        raise HTTPException(404, str(e)) from e


@app.post("/api/emit_vpto")
def emit_vpto(body: EmitVPTOBody) -> dict[str, Any]:
    """Emit current source with an optional expand preference."""
    preferred = body.preferred_expand
    if preferred is None and body.path_id:
        try:
            low = pipeline.lower_path(body.pattern_id, body.path_id)
            preferred = pipeline.preferred_expand_from_morphs(low.get("morphs") or [])
        except KeyError:
            preferred = None
    return compiler.emit_vpto(
        body.vmi_source, body.pattern_id, preferred_expand=preferred
    )


@app.post("/api/compile_algebra")
def compile_algebra(body: CompileAlgebraBody) -> dict[str, Any]:
    """Validated algebra → PTOAS override layout plan → final VPTO."""
    result = compiler.compile_algebra_vpto(
        body.vmi_source,
        body.algebra_ir,
        body.pattern_id,
        G=body.G,
        dtype=body.dtype,
    )
    _, morphs = pipeline.parse_algebra_ir(body.algebra_ir)
    correlation = anchors.correlate_algebra_to_vmi(
        body.vmi_source, morphs, G=body.G
    )
    dsl_provenance = body.dsl_provenance
    if dsl_provenance is None and body.dsl_source:
        try:
            dsl_provenance = dsl_compiler.correlate_dsl_to_vmi(
                body.dsl_source, body.vmi_source
            )
        except dsl_compiler.DSLValidationError:
            dsl_provenance = None
    anchors.attach_dsl_provenance(correlation, dsl_provenance)
    anchors.attach_vpto_evidence(correlation, result.get("vpto") or "")
    result["correlation"] = correlation
    if result.get("assigned_vmi") and result.get("vpto"):
        result["vmi_vpto_trace"] = anchors.correlate_assigned_to_vpto(
            result["assigned_vmi"], result["vpto"]
        )
    return result


class CorrelateVptoBody(BaseModel):
    assigned_vmi: str
    vpto: str


@app.post("/api/correlate_vpto")
def correlate_vpto(body: CorrelateVptoBody) -> dict[str, Any]:
    """Heuristic 1:n Assigned-VMI ↔ expanded VPTO line map for UI highlight."""
    return anchors.correlate_assigned_to_vpto(body.assigned_vmi, body.vpto)


@app.post("/api/compile_dual_path")
def compile_dual_path(body: DualPathBody) -> dict[str, Any]:
    """Compile the same VMI with legacy vs auto/override PTOAS lanes."""
    plan_text = body.layout_plan_text
    if plan_text is None and body.algebra_ir:
        path_id, morphs = pipeline.parse_algebra_ir(body.algebra_ir)
        preferred = pipeline.preferred_expand_from_morphs(morphs)
        plan_text = compiler.morphs_to_layout_plan_text(
            morphs, preferred_expand=preferred, G=body.G, source="override"
        )
        body.plan_mode = "override"
        _ = path_id
    try:
        dual = compiler.compile_dual_path_vpto(
            body.vmi_source,
            body.pattern_id,
            plan_mode=body.plan_mode,
            layout_plan_text=plan_text,
        )
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    plan = dual.get("plan") or {}
    if plan.get("assigned_vmi") and plan.get("vpto"):
        dual["vmi_vpto_trace"] = anchors.correlate_assigned_to_vpto(
            plan["assigned_vmi"], plan["vpto"]
        )
    return dual


@app.post("/api/exact_ca")
def exact_ca(body: ExactCaBody) -> dict[str, Any]:
    """Exact fatobj CA for the current VMI + custom layout algebra."""
    if not body.algebra_ir and not body.layout_plan_text:
        raise HTTPException(400, "algebra_ir or layout_plan_text required")
    return exact_ca_jobs.start_exact_ca(
        pattern_id=body.pattern_id,
        vmi_source=body.vmi_source,
        algebra_ir=body.algebra_ir,
        layout_plan_text=body.layout_plan_text,
        G=body.G,
        dtype=body.dtype,
        run_opsim=body.run_opsim,
        seed=body.seed,
    )


@app.post("/api/compile_ca")
def compile_ca(body: CompileBody) -> dict[str, Any]:
    return ca_jobs.start_compile_ca(
        pattern_id=body.pattern_id,
        path_id=body.path_id,
        vmi_source=body.vmi_source,
        m=body.m,
        n=body.n,
        G=body.G,
        dtype=body.dtype,
        run_opsim=body.run_opsim,
    )


@app.post("/api/compile_ca_batch")
def compile_ca_batch(body: BatchBody) -> dict[str, Any]:
    return ca_jobs.start_batch(
        pattern_id=body.pattern_id,
        path_ids=body.path_ids,
        vmi_source=body.vmi_source,
        m=body.m,
        n=body.n,
        G=body.G,
        dtype=body.dtype,
        run_opsim=body.run_opsim,
    )


@app.get("/api/ca_proof")
def ca_proof(pattern_id: str | None = None) -> dict[str, Any]:
    """Phase 1.5 evidence table (cached wave-1 opsim + gallery mapping)."""
    proof_json = pipeline.LAYOUT_ROOT / "heatmaps" / "explorer_ca_proof.json"
    if proof_json.exists() and pattern_id is None:
        return json.loads(proof_json.read_text())
    rows = []
    ids = [pattern_id] if pattern_id else [t["id"] for t in pipeline.list_templates()]
    for pid in ids:
        try:
            analysis = pipeline.analyze(pattern_id=pid)
        except KeyError as e:
            raise HTTPException(404, str(e)) from e
        for path in analysis["pattern"]["paths"]:
            pr = path.get("ca_proof") or {}
            rows.append(
                {
                    "pattern_id": pid,
                    "path_id": path["id"],
                    "label": path.get("label"),
                    "status_catalog": path.get("status"),
                    **{k: pr.get(k) for k in (
                        "wave1_cell", "proven", "compile_ok", "correctness_ok",
                        "status", "note", "metrics",
                    )},
                }
            )
    return {"rows": rows, "source": "live" if not proof_json.exists() else "live+filter"}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> dict[str, Any]:
    j = ca_jobs.get_job(job_id) or exact_ca_jobs.get_job(job_id)
    if not j:
        raise HTTPException(404, "job not found")
    return j


@app.get("/api/jobs")
def jobs() -> dict[str, Any]:
    return {"jobs": ca_jobs.list_jobs()}


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "index.html")


_runs = ROOT / "runs"
_runs.mkdir(exist_ok=True)
app.mount("/runs", StaticFiles(directory=str(_runs)), name="runs")


def main() -> None:
    import uvicorn

    uvicorn.run(
        "server.app:app",
        host="0.0.0.0",
        port=8765,
        reload=False,
        app_dir=str(ROOT),
    )


if __name__ == "__main__":
    main()
