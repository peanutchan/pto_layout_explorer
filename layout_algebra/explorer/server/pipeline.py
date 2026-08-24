"""Shared layout-algebra explorer pipeline (analyze / validate / lower / cost)."""

from __future__ import annotations

import json
import re
import sys
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

EXPLORER_ROOT = Path(__file__).resolve().parents[1]
LAYOUT_ROOT = EXPLORER_ROOT.parent
SCRIPTS = LAYOUT_ROOT / "scripts"
PATTERNS_PATH = EXPLORER_ROOT / "patterns.json"
CAPS_PATH = LAYOUT_ROOT / "target_caps_a5.calibrated.yaml"
RUNS_DIR = EXPLORER_ROOT / "runs"
TEMPLATES_DIR = EXPLORER_ROOT / "templates"
DSL_TEMPLATES_DIR = EXPLORER_ROOT / "templates_dsl"

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from cost_model import (  # type: ignore  # noqa: E402
    load_caps,
    score_group_expand,
    score_scalar_bcast,
)

from . import ca_map  # noqa: E402
from .factory_synopsis import factory_synopsis  # noqa: E402
from .inference_lab import build_inference_lab  # noqa: E402
from .l0_corpus import expand_l0_ids, l0_stub_pattern  # noqa: E402
from .pto_vmi_demos import (  # noqa: E402
    DEMO_FAMILIES,
    demo_pattern,
    demo_picker_row,
    resolve_dsl_path,
)

# Map explorer path ids → cost_model names
COST_ALIAS = {
    "compact_st_brc": "ub_brc",
    "compact_st_e2b": "ub_brc",
    "infer_materialize_e2b": "ub_brc",
    "infer_materialize_brc": "ub_brc",
    "infer_stagesplit_e2b": "ub_brc",
    "hoist_brc_blk": "ub_brc",
    "per_row_reload": "ub_brc",
    "keeplive_vbrc": "vbrc",
    "infer_keeplive_vbrc": "vbrc",
    "vbrc": "vbrc",
    "exu_expand": "vselr",
    "keeplive_vselr": "vselr",
    "infer_keeplive_vselr": "vselr",
    "vselr": "vselr",
    "split_vf": "ub_brc",
    "oracle_vgroup_bcast": "oracle_vgroup_bcast",
    "infer_proposed_vgroup_bcast": "oracle_vgroup_bcast",
    "vdupv_pk4": "vdup",
    "brc_load": "brc_mem",
    "e2b": "ub_brc",
    "direct_vcgmax": "oracle_vcgmax_bcast",
}

PTOAS_CURRENT = {
    "id": "ptoas_current",
    "label": "PTOAS current (as-is lower)",
    "status": "compiler_baseline",
    "morphs": ["(inferred after ptoas)"],
    "mi_ir": "// run Compile & CA on this path to dump real VPTO / pto.mi",
    "cost_hint": None,
    "cost_note": "baseline: full ptoas on input VMI, no morph rewrite",
    "default_compare": True,
}


@dataclass
class Diagnose:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def load_patterns() -> dict[str, Any]:
    return json.loads(PATTERNS_PATH.read_text())


def get_pattern(pattern_id: str) -> dict[str, Any] | None:
    for p in load_patterns()["patterns"]:
        if p["id"] == pattern_id:
            return deepcopy(p)
    demo = demo_pattern(pattern_id)
    if demo:
        return deepcopy(demo)
    stub = l0_stub_pattern(pattern_id)
    return deepcopy(stub) if stub else None


def inject_ptoas_current(pattern: dict[str, Any]) -> dict[str, Any]:
    paths = pattern.setdefault("paths", [])
    if not any(x.get("id") == "ptoas_current" for x in paths):
        paths.insert(0, deepcopy(PTOAS_CURRENT))
    # A complete .pto module is the editable compiler input when available.
    # The shorter logical_ir remains useful as the benchmark-pattern summary.
    template = TEMPLATES_DIR / f"{pattern.get('id')}.pto"
    pattern.setdefault(
        "vmi_source",
        template.read_text() if template.exists() else pattern.get("logical_ir", ""),
    )
    dsl_template = DSL_TEMPLATES_DIR / f"{pattern.get('id')}.py"
    if dsl_template.exists():
        pattern.setdefault("dsl_source", dsl_template.read_text())
        pattern.setdefault("source_kind", "pto_dsl_python")
    else:
        demo_dsl = resolve_dsl_path(str(pattern.get("id") or ""))
        if demo_dsl is not None:
            pattern.setdefault("dsl_source", demo_dsl.read_text())
            pattern.setdefault("source_kind", "pto_dsl_python")
            pattern.setdefault("corpus", "pto_vmi_demo")
        else:
            pattern.setdefault("dsl_source", "")
            pattern.setdefault("source_kind", "unified_vmi_ir_fallback")
    return pattern


def preferred_expand_from_morphs(morphs: list[str]) -> str | None:
    for morph in morphs:
        low = morph.lower()
        if "expand" not in low:
            continue
        if "vselr" in low:
            return "vselr"
        if "vbrc" in low or "vdup" in low:
            return "vbrc"
        if "e2b" in low:
            return "e2b"
        if "brc" in low:
            return "brc"
        if "vgroup_bcast" in low or "proposed" in low:
            return None  # proposed HW — do not stamp current-ISA attr
    return None


def inject_algebra_hints_into_vmi(vmi_source: str, preferred_expand: str | None) -> str:
    """Stamp module attr `pto.vmi.preferred_expand` for Phase-3 PTOAS consumption."""
    if not preferred_expand:
        return vmi_source
    # Already present (op or module).
    if re.search(r"preferred_expand\s*=", vmi_source) or re.search(
        r'pto\.vmi\.preferred_expand\s*=', vmi_source
    ):
        return vmi_source
    attr = f'pto.vmi.preferred_expand = "{preferred_expand}"'
    # Prefer rewriting an existing module attributes { ... } block.
    m = re.search(r"(module\s+attributes\s*\{)([^}]*)(\})", vmi_source, re.S)
    if m:
        body = m.group(2).rstrip()
        if body and not body.rstrip().endswith(","):
            body = body.rstrip() + ",\n  "
        elif body:
            body = body + "\n  "
        else:
            body = "\n  "
        return (
            vmi_source[: m.start()]
            + m.group(1)
            + body
            + attr
            + "\n"
            + m.group(3)
            + vmi_source[m.end() :]
        )
    # Bare `module {` → promote to attributes form.
    m2 = re.search(r"\bmodule\s*\{", vmi_source)
    if m2:
        return (
            vmi_source[: m2.start()]
            + f"module attributes {{{attr}}} {{"
            + vmi_source[m2.end() :]
        )
    return f"// layout.algebra injected\nmodule attributes {{{attr}}} {{\n{vmi_source}\n}}\n"


def emit_algebra_hints(pattern_id: str, path_id: str, morphs: list[str]) -> str:
    """Comment-form hints for future PTOAS consumption (Phase 3 contract)."""
    pref = preferred_expand_from_morphs(morphs)
    lines = [
        f"// layout.algebra.hint path={path_id} pattern={pattern_id}",
        f"// layout.algebra.morphs = {' -> '.join(morphs)}",
    ]
    if pref:
        lines.append(f"// layout.algebra.preferred_expand = {pref}")
    joined = " ".join(morphs).lower()
    lines.append(
        f"// layout.algebra.materialize_boundary = "
        f"{'true' if 'materializeboundary' in joined else 'false'}"
    )
    lines.append(
        f"// layout.algebra.stage_split = "
        f"{'true' if 'stagesplit' in joined else 'false'}"
    )
    return "\n".join(lines)


def render_algebra_ir(pattern_id: str, path_id: str, morphs: list[str]) -> str:
    body = "\n".join(f"  {morph}" for morph in morphs)
    hints = emit_algebra_hints(pattern_id, path_id, morphs)
    return (
        f"{hints}\n"
        f"layout.algebra @{pattern_id} path={path_id} {{\n"
        "  input logical_vmi\n"
        f"{body}\n"
        "}"
    )


def roundtrip_algebra(
    declared: list[str], inferred: list[str]
) -> dict[str, Any]:
    """Check whether inferred VPTO tokens honor declared morph intent."""
    errors: list[str] = []
    warnings: list[str] = []
    inf = " | ".join(inferred).lower()
    for morph in declared:
        low = morph.lower()
        if low.startswith("(") or low.startswith("input"):
            continue
        if low.startswith("keeplive"):
            continue
        if low.startswith("materializeboundary"):
            # materialize may be folded; warn if no store/load residue either
            if "ensure_layout" not in inf and "expand(" not in inf and "brc" not in inf:
                warnings.append(
                    "MaterializeBoundary: no clear residue in inferred tokens "
                    "(may be folded into Expand load)"
                )
            continue
        if low.startswith("stagesplit"):
            warnings.append("StageSplit: cannot verify VF cut from MI tokens alone")
            continue
        if "expand" in low and "e2b" in low:
            if "e2b" not in inf:
                errors.append(f"declared {morph} but inferred IR lacks E2B")
        elif "expand" in low and "vselr" in low:
            if "vselr" not in inf:
                errors.append(f"declared {morph} but inferred IR lacks vselr")
        elif "expand" in low and "vbrc" in low:
            if "vselr" in inf:
                errors.append(
                    f"declared {morph} but compiler VPTO contains vselr"
                )
            elif "vbrc" not in inf and "vdup" not in inf:
                errors.append(f"declared {morph} but inferred IR lacks vbrc/vdup")
        elif "expand" in low and "brc" in low:
            if "brc" not in inf and "e2b" not in inf:
                errors.append(f"declared {morph} but inferred IR lacks BRC/E2B")
        elif low.startswith("pack") and "pk4" in low:
            # Catalog Pack(PK4) is satisfied by either an LSU PK4 dist or the
            # common part-cvt + ui8 store packing sequence PTOAS emits today.
            if "pk4" not in inf and "pack(part" not in inf:
                errors.append(
                    f"declared {morph} but inferred IR lacks PK4/part packing"
                )
        elif low.startswith("deintlv"):
            if "dintlv" not in inf and "deintlv" not in inf:
                errors.append(f"declared {morph} but inferred IR lacks DINTLV")
        elif low.startswith("intlv") and "dintlv" not in low:
            if "intlv" not in inf:
                errors.append(f"declared {morph} but inferred IR lacks INTLV")
        elif low.startswith("tonz"):
            if "nz" not in inf and "vsstb" not in inf:
                errors.append(f"declared {morph} but inferred IR lacks NZ/vsstb")
        elif "masked_recompute" in low or "proposed" in low:
            warnings.append(f"{morph}: no current-ISA round-trip expected")
    if "ensure_layout" in inf:
        warnings.append("residual ensure_layout present (allowed)")
    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "declared": declared,
        "inferred": inferred,
    }


def parse_algebra_ir(algebra_ir: str) -> tuple[str | None, list[str]]:
    """Parse the deliberately small editable layout-algebra notation."""
    path_match = re.search(r"\bpath\s*=\s*([A-Za-z0-9_.-]+)", algebra_ir)
    path_id = path_match.group(1) if path_match else None
    morphs: list[str] = []
    for raw in algebra_ir.splitlines():
        line = raw.strip().rstrip(";")
        if (
            not line
            or line.startswith("//")
            or line.startswith("layout.algebra")
            or line in ("{", "}")
            or line.startswith("input ")
        ):
            continue
        # Also accept a single A -> B -> C line.
        morphs.extend(x.strip() for x in line.split("->") if x.strip())
    return path_id, morphs


def mi_from_morphs(morphs: list[str]) -> str:
    """Show the MI consequences of an edited algebra path.

    This is a morph-boundary fragment, NOT a complete VF / CA entry module.
    """
    rows: list[str] = [
        "// INTENT FRAGMENT ONLY — not a runnable VF start / not CA IR",
        "// Real CA uses wave-1 TileLang factories (expand_paths.py).",
    ]
    for morph in morphs:
        low = morph.lower()
        if low.startswith("keeplive"):
            rows.append("// KeepLive: no data-movement MI")
        elif low.startswith("compact"):
            rows.append(
                "// … prior: vcmax/reduce produces %amax (compact) — not shown"
            )
            rows.append("vsts %amax, %ub {group=G}  // Compact materialize (boundary)")
        elif low.startswith("materializeboundary"):
            rows.append(
                "// MaterializeBoundary: ST view (compact) ≠ LD view (expand)"
            )
            rows.append("// typically: end of VF0 store / start of VF1 load")
        elif "expand" in low and "e2b" in low:
            rows.append("vlds %expanded, %compact_mem {dist=E2B_B*}  // Expand")
        elif "expand" in low and ("brc" in low and "vbrc" not in low):
            rows.append(
                "vlds %expanded, %compact_mem {dist=BRC_*}  // Expand "
                "(catalog may say BRC_BLK; ISA may emit BRC_B*/E2B)"
            )
        elif "expand" in low and "vbrc" in low:
            rows.append("vdup/vbrc %expanded, %compact  // Expand in-register")
        elif "expand" in low and "vselr" in low:
            rows.append("vselr %expanded, %compact, %index  // Expand")
        elif low.startswith("deintlv"):
            rows.append("%even, %odd = vldsx2 %src {dist=DINTLV_B*}")
        elif low.startswith("intlv"):
            rows.append("vstsx2 %even, %odd, %dst {dist=INTLV_B*}")
        elif low.startswith("pack") and "pk4" in low:
            rows.append("vsts %packed, %dst {dist=PK4_B32}  // Pack (after apply)")
        elif low.startswith("pack"):
            rows.append("vpack %packed, %wide")
        elif low.startswith("unpack") and "unpk4" in low:
            rows.append("vlds %wide, %src {dist=UNPK4}")
        elif low.startswith("unpack"):
            rows.append("vlds %wide, %src {dist=UNPK_B*}")
        elif low.startswith("partconvert"):
            rows.append("vcvt %dst, %src {part=PART_*}")
        elif low.startswith("tovlane") or "vcg" in low:
            rows.append("vcg* %compact, %vlane_input")
        elif low.startswith("gather"):
            rows.append("vgather2 %dst, %src, %index")
        elif low.startswith("scatter"):
            rows.append("vscatter %src, %index, %dst")
        elif low.startswith("tonz"):
            rows.append("vsstb %src, %dst_nz")
        elif low.startswith("stagesplit"):
            rows.append(
                "// StageSplit: cut VF0 (produce compact) / VF1 (expand+apply)"
            )
        elif "masked_recompute" in low:
            rows.append("// ERROR: masked_recompute has no lowering")
        else:
            rows.append(f"// unresolved morph: {morph}")
    return "\n".join(rows) if len(rows) > 2 else "// identity path"


def list_templates() -> list[dict[str, Any]]:
    out = [demo_picker_row(fam) for fam in DEMO_FAMILIES]
    l0_ids = expand_l0_ids()
    l0_set = set(l0_ids)
    for p in load_patterns()["patterns"]:
        p = inject_ptoas_current(p)
        legal = [
            x
            for x in p["paths"]
            if str(x.get("status", "")).startswith("legal")
            or x.get("status") in ("partial_legalize", "compiler_baseline")
        ]
        scored = _score_pattern_paths(p)
        best = scored.get("cost_model_best_id")
        vmi_path = TEMPLATES_DIR / f"{p['id']}.pto"
        out.append(
            {
                "id": p["id"],
                "title": p["title"],
                "family": p["family"],
                "rules": p["rules"],
                "dtype": p["dtype"],
                "G": p["G"],
                "layout_space": p["layout_space"],
                "n_paths": len(p["paths"]),
                "n_legal": len(legal),
                "cost_model_best_id": best,
                "default_slots": default_slots(p, best),
                "has_dsl": bool(p.get("dsl_source")),
                "has_vmi_fixture": vmi_path.exists(),
                "source_kind": p.get("source_kind") or "",
                "corpus": "gallery",
                "l0_locked": p["id"] in l0_set,
                "fixture_missing": not vmi_path.exists(),
            }
        )
    seen = {t["id"] for t in out}
    for bid in l0_ids:
        if bid in seen:
            continue
        stub = l0_stub_pattern(bid)
        if not stub:
            continue
        out.append(
            {
                "id": stub["id"],
                "title": stub["title"],
                "family": stub["family"],
                "rules": stub["rules"],
                "dtype": stub["dtype"],
                "G": stub["G"],
                "layout_space": stub["layout_space"],
                "n_paths": 0,
                "n_legal": 0,
                "cost_model_best_id": None,
                "default_slots": [],
                "has_dsl": False,
                "has_vmi_fixture": False,
                "source_kind": "l0_locked",
                "corpus": "l0_locked",
                "l0_locked": True,
                "fixture_missing": True,
            }
        )
    return out


def default_slots(pattern: dict[str, Any], best_id: str | None) -> list[str]:
    """A=ptoas_current, B=cost/auto best, C=next Legal compare (skip missing_lowering)."""
    paths = pattern.get("paths") or []
    ids = [x["id"] for x in paths]

    def _is_slottable(p: dict[str, Any]) -> bool:
        st = str(p.get("status") or "")
        if p.get("id") == "ptoas_current":
            return True
        # Theory-only / no lowering must not occupy A/B/C by default.
        if st in ("missing_lowering", "proposed_hw", "proposed", "reject"):
            return False
        # BRC_BLK morphs are never slot defaults even if status drifts.
        joined = " ".join(p.get("morphs") or []).lower()
        if "expand(" in joined and ",brc)" in joined and "vbrc" not in joined:
            return False
        if st.startswith("legal") or st in ("partial_legalize", "compiler_baseline"):
            return True
        return False

    def _family(p: dict[str, Any]) -> str:
        joined = " ".join(p.get("morphs") or []).lower()
        if "stagesplit" in joined:
            return "stagesplit"
        if "materialize" in joined and "e2b" in joined:
            return "materialize_e2b"
        if "vselr" in joined:
            return "vselr"
        if "vbrc" in joined:
            return "vbrc"
        if "keeplive" in joined:
            return "keeplive"
        return p.get("id") or ""

    a = "ptoas_current" if "ptoas_current" in ids else (ids[0] if ids else "")
    b = best_id if best_id and best_id in ids else None
    if b:
        bp = next((x for x in paths if x["id"] == b), None)
        if bp is not None and not _is_slottable(bp):
            b = None
    if not b:
        for x in paths:
            if x["id"] != a and _is_slottable(x):
                b = x["id"]
                break
    b_fam = _family(next((x for x in paths if x["id"] == b), {}) or {})

    c = None
    # Prefer a different Legal family than B (e.g. Materialize+e2b vs KeepLive+vbrc).
    for x in paths:
        if x.get("default_compare") and x["id"] not in (a, b) and _is_slottable(x):
            if _family(x) != b_fam:
                c = x["id"]
                break
    if not c:
        for x in paths:
            if x["id"] not in (a, b) and _is_slottable(x) and _family(x) != b_fam:
                c = x["id"]
                break
    if not c:
        for x in paths:
            if x.get("default_compare") and x["id"] not in (a, b) and _is_slottable(x):
                c = x["id"]
                break
    if not c:
        for x in paths:
            if x["id"] not in (a, b) and _is_slottable(x):
                c = x["id"]
                break
    return [a, b or a, c or b or a]


def _score_pattern_paths(pattern: dict[str, Any]) -> dict[str, Any]:
    caps = load_caps(CAPS_PATH if CAPS_PATH.exists() else None)
    G = int(pattern.get("G") or 8)
    K = 2 if G >= 8 else 1
    family = pattern.get("family", "")

    if family in ("quant", "broadcast") or "R3" in pattern.get("rules", []):
        ranked = score_group_expand(caps, K=K, extra_vf=0)
    elif "R1" in pattern.get("rules", []):
        ranked = score_scalar_bcast(caps, K=1)
    else:
        ranked = score_group_expand(caps, K=K, extra_vf=0)

    cost_by_alias = {p.name: p for p in ranked}
    annotated = []
    best_id = None
    best_score = None
    for path in pattern["paths"]:
        pid = path["id"]
        morphs = path.get("morphs") or []
        from .enumerate import ca_cell_for_inferred

        cell_override = None
        if path.get("source") == "inferred":
            cell_override = ca_cell_for_inferred(pattern["id"], morphs)
        proof = ca_map.lookup_ca_proof(
            pattern["id"],
            pid,
            wave1_cell_override=cell_override,
            morphs=morphs if path.get("source") == "inferred" else None,
        )
        cell = proof.get("wave1_cell")
        synopsis = factory_synopsis(cell)
        intent = path.get("mi_ir") or ""
        # Prefer morph-generated fragment with safety banner when morphs exist.
        if path.get("morphs") and pid != "ptoas_current":
            intent = mi_from_morphs(path.get("morphs", []))
        if pid == "ptoas_current":
            annotated.append(
                {
                    **path,
                    "algebra_ir": render_algebra_ir(
                        pattern["id"], pid, path.get("morphs", [])
                    ),
                    "algebra_hints": emit_algebra_hints(
                        pattern["id"], pid, path.get("morphs", [])
                    ),
                    "cost_model_score": None,
                    "cost_model_name": None,
                    "ca_proof": proof,
                    "intent_mi_sketch": intent,
                    "ca_factory_cell": None,
                    "ca_factory_synopsis": None,
                    "layer_note": (
                        "ptoas_current: compiler VPTO from input .pto. "
                        "Inferred-path CA uses wave-1 factories when morphs match."
                    ),
                }
            )
            continue
        alias = COST_ALIAS.get(pid)
        # also map path cost_hint styles
        if alias is None:
            for key, name in COST_ALIAS.items():
                if key in pid:
                    alias = name
                    break
        entry = {
            **path,
            "algebra_ir": render_algebra_ir(
                pattern["id"], pid, path.get("morphs", [])
            ),
            "algebra_hints": emit_algebra_hints(
                pattern["id"], pid, path.get("morphs", [])
            ),
            "cost_model_name": alias,
            "cost_model_score": None,
            "ca_proof": proof,
            "intent_mi_sketch": intent,
            "ca_factory_cell": cell,
            "ca_factory_synopsis": synopsis,
            "layer_note": (
                "Inferred from VMI + ISA rules. Intent sketch ≠ VPTO. "
                f"CA from wave-1 factory {cell}." if cell else
                "Inferred from VMI + ISA rules; no wave-1 factory → theory-only."
            ),
        }
        if alias and alias in cost_by_alias:
            sc = cost_by_alias[alias].score
            entry["cost_model_score"] = sc
            entry["cost_model_detail"] = cost_by_alias[alias].detail
            status = str(path.get("status", ""))
            if status.startswith("legal") or status == "partial_legalize":
                if best_score is None or sc < best_score:
                    best_score = sc
                    best_id = pid
        elif path.get("cost_hint") is not None and str(path.get("status", "")).startswith(
            "legal"
        ):
            # fall back to cost_hint as soft score for non-expand families
            sc = float(path["cost_hint"])
            entry["cost_model_score"] = sc
            if best_score is None or sc < best_score:
                best_score = sc
                best_id = pid
        annotated.append(entry)

    return {
        "paths": annotated,
        "cost_model_best_id": best_id,
        "cost_ranking": [
            {"name": p.name, "mi": p.mi, "score": p.score, "detail": p.detail} for p in ranked
        ],
    }


def analyze(
    pattern_id: str | None = None,
    vmi_source: str | None = None,
    G: int | None = None,
    m: int = 8,
    n: int = 256,
    dtype: str | None = None,
    *,
    infer_paths: bool = True,
    compile_candidates: bool = False,
) -> dict[str, Any]:
    from .enumerate import enumerate_candidates

    if pattern_id:
        pattern = get_pattern(pattern_id)
        if not pattern:
            raise KeyError(f"unknown pattern: {pattern_id}")
    else:
        pattern = {
            "id": "custom",
            "title": "custom VMI",
            "family": "custom",
            "rules": [],
            "dtype": dtype or "f32",
            "G": G or 8,
            "logical_ir": vmi_source or "",
            "layout_space": "user-provided",
            "paths": [],
        }

    # Resolve the editable VMI module (template or user paste).
    # Blank text is not a fixture — fall back to templates/<id>.pto so
    # no-DSL gallery rows still analyze. inject_* uses setdefault, so a
    # real pasted VMI wins and DSL metadata still attaches.
    if vmi_source is not None and str(vmi_source).strip():
        pattern["vmi_source"] = vmi_source
        pattern["logical_ir"] = vmi_source
    pattern = inject_ptoas_current(pattern)
    vmi = pattern.get("vmi_source") or pattern.get("logical_ir") or ""

    if G is not None:
        pattern["G"] = G
    if dtype is not None:
        pattern["dtype"] = dtype

    inferred_meta: dict[str, Any] | None = None
    if infer_paths and vmi.strip():
        inferred_meta = enumerate_candidates(
            vmi,
            G=int(pattern.get("G") or 8),
            dtype=str(pattern.get("dtype") or "f32"),
            pattern_id=pattern["id"],
        )
        # Online paths replace the hardcoded gallery list. Catalog JSON remains
        # available as CI fixtures / CA cell hints via morph signature.
        pattern["paths"] = [deepcopy(PTOAS_CURRENT), *inferred_meta["paths"]]
        pattern["layout_space"] = inferred_meta["layout_space"]
        pattern["infer_facts"] = inferred_meta["facts"]
        if inferred_meta["facts"].get("primary_G") and G is None:
            pattern["G"] = inferred_meta["facts"]["primary_G"]
        if inferred_meta["facts"].get("dtype_hint") and dtype is None:
            # Keep gallery dtype if richer (bf16→fp8); else use hint.
            if not pattern.get("dtype") or pattern["dtype"] in ("f32", "bf16"):
                if "→" not in str(pattern.get("dtype", "")):
                    pattern["dtype"] = inferred_meta["facts"]["dtype_hint"]
    else:
        pattern = inject_ptoas_current(pattern)

    scored = _score_pattern_paths(pattern)
    pattern["paths"] = scored["paths"]
    best = scored["cost_model_best_id"]
    slots = default_slots(pattern, best)

    auto_meta: dict[str, Any] | None = None
    if vmi.strip():
        from .auto_infer import auto_infer_layout

        auto_meta = auto_infer_layout(
            vmi,
            G=int(pattern.get("G") or 8),
            dtype=str(pattern.get("dtype") or "f32"),
            pattern_id=pattern["id"],
        )
        # Prefer auto champion as cost_model_best when available.
        if auto_meta.get("champion_id"):
            best = auto_meta["champion_id"]
            # Seed a synthetic path so slot pickers / tables can reference it.
            champ = auto_meta.get("champion") or {}
            if champ and not any(p.get("id") == champ["id"] for p in pattern["paths"]):
                pattern["paths"].append(
                    {
                        "id": champ["id"],
                        "label": f"[auto] {champ.get('label')}",
                        "status": "legal",
                        "morphs": champ.get("morphs") or [],
                        "source": "auto_infer",
                        "cost_model_score": champ.get("score"),
                        "cost_note": champ.get("cost_detail") or "auto argmin",
                        "default_compare": True,
                        "selected_auto": True,
                    }
                )
            slots = default_slots(pattern, best)

    compile_results: dict[str, Any] = {}
    if compile_candidates and vmi.strip():
        from .compiler import compile_algebra_vpto

        for path in pattern["paths"]:
            if path["id"] == "ptoas_current":
                continue
            if not str(path.get("status", "")).startswith("legal") and path.get(
                "status"
            ) not in ("partial_legalize",):
                # Still try reject cases so the UI can show diagnostics.
                pass
            algebra = path.get("algebra_ir") or render_algebra_ir(
                pattern["id"], path["id"], path.get("morphs") or []
            )
            compile_results[path["id"]] = compile_algebra_vpto(
                vmi,
                algebra,
                pattern["id"],
                G=int(pattern.get("G") or 8),
                dtype=str(pattern.get("dtype") or "f32"),
            )

    proven_ids = [
        p["id"] for p in pattern["paths"] if (p.get("ca_proof") or {}).get("proven")
    ]
    inference_lab = build_inference_lab(
        vmi,
        pattern_id=pattern["id"],
        G=int(pattern.get("G") or 8),
        dtype=str(pattern.get("dtype") or "f32"),
        auto_infer=auto_meta,
    )
    has_dsl = bool(str(pattern.get("dsl_source") or "").strip())
    return {
        "pattern": pattern,
        "vars": {"m": m, "n": n, "G": pattern["G"], "dtype": pattern["dtype"]},
        "cost_model_best_id": best,
        "default_slots": slots,
        "cost_ranking": scored["cost_ranking"],
        "ca_proven_path_ids": proven_ids,
        "inferred": inferred_meta,
        "auto_infer": auto_meta,
        "inference_lab": inference_lab,
        "has_dsl": has_dsl,
        "path_source": "inferred_from_vmi" if inferred_meta else "catalog",
        "compile_results": compile_results,
        "note": (
            "Primary object is inference_lab (Legal tree + rooftop + residual). "
            "Q-VMI-01 uses the specialized expand-site slice; other gallery "
            "fixtures use a generic tree from the .pto VMI + auto_infer. "
            "Morph-path tables are secondary compiler evidence. "
            "Intent sketch ≠ compiler VPTO. Proven paths require CA evidence."
        ),
    }


def validate_morphs(morphs: list[str], G: int = 8, dtype: str = "f32") -> Diagnose:
    errors: list[str] = []
    warnings: list[str] = []
    text = " ".join(morphs)
    joined = " → ".join(morphs)

    known_roots = (
        "KeepLive",
        "Compact",
        "Expand",
        "Deintlv",
        "Intlv",
        "Pack",
        "Unpack",
        "MaterializeBoundary",
        "StageSplit",
        "Split",
        "ToVLane",
        "FromVLane",
        "PartConvert",
        "Gather",
        "Scatter",
        "ToNZ",
        "FromNZ",
        "VlPack",
        "HostTile",
        "vcg",
    )
    for morph in morphs:
        if not morph.startswith(known_roots):
            errors.append(f"unknown layout-algebra operation: {morph}")

    compact_groups = [
        int(x) for x in re.findall(r"\bCompact\((\d+)\)", text)
    ]
    expand_groups = [
        int(x) for x in re.findall(r"\bExpand\((\d+)\s*,", text)
    ]
    if compact_groups and expand_groups and compact_groups[-1] != expand_groups[0]:
        errors.append(
            "Compact/Expand group mismatch: "
            f"G={compact_groups[-1]} vs G={expand_groups[0]}"
        )

    if "masked_recompute" in text:
        errors.append("Expand(masked_recompute): missing_lowering in PTOAS-vmi")
    # StageSplit is Legal and applied by PTOAS (vecscope cut) — not a soft warning.
    if re.search(r"\bExpand\(\s*\d+\s*,\s*brc\)", text) and G != 1:
        errors.append(
            f"Expand({G},brc)/BRC_BLK not lowered in current PTOAS "
            "(G=1 BRC_B* only). Use Expand(e2b) or Expand(vbrc)."
        )
    if "vcg" in text.lower() or "ToVLane" in text:
        # crude 32B check: for f16/bf16 G must make C*sizeof % 32 == 0 with VL grouping
        # elems_per_group = VL/G; VL=256/sizeof roughly — use G in {1,2,4,8}
        if G not in (1, 2, 4, 8):
            errors.append(f"group G={G} not in legal set {{1,2,4,8}} for vcg*/ToVLane")
        if "bf16" in dtype.lower() and "vcg" in text.lower():
            warnings.append("bf16 on vcg*: gap on A5 micro-isa list — may be illegal")
    if "vselr" in text.lower():
        warnings.append("Expand(vselr): partial_legalize on some TileLang/PTOAS stacks")
    if "HostTile" in text:
        warnings.append("HostTile is control-only — not a device morph win")
    if "proposed" in text.lower() or "vgroup_bcast" in text:
        warnings.append("proposed HW path — no current-ISA CA")

    # mutual exclusion heuristic
    if "dist" in joined and "group=" in joined and "MaterializeBoundary" not in joined:
        warnings.append("LD/ST mutual exclusion: dist_mode ⊥ group on a single op")

    return Diagnose(ok=len(errors) == 0, errors=errors, warnings=warnings)


def _resolve_path(
    pattern_id: str,
    path_id: str,
    *,
    vmi_source: str | None = None,
    G: int | None = None,
    dtype: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Resolve a path from catalog, online Legal enum, or auto_infer witnesses."""
    from .auto_infer import auto_infer_layout
    from .enumerate import enumerate_candidates

    pattern = inject_ptoas_current(get_pattern(pattern_id) or {"id": pattern_id, "paths": []})
    path = next((p for p in pattern.get("paths", []) if p["id"] == path_id), None)
    if path:
        return pattern, path

    vmi = (vmi_source or pattern.get("vmi_source") or pattern.get("logical_ir") or "")
    g = int(G or pattern.get("G") or 8)
    dt = str(dtype or pattern.get("dtype") or "f32")
    if not vmi.strip():
        raise KeyError(path_id)

    inferred = enumerate_candidates(
        vmi, G=g, dtype=dt, pattern_id=pattern_id
    )
    path = next((p for p in inferred["paths"] if p["id"] == path_id), None)
    if path:
        pattern["paths"] = [deepcopy(PTOAS_CURRENT), *inferred["paths"]]
        pattern["G"] = g
        pattern["dtype"] = dt
        return pattern, path

    # Auto champions (auto_keeplive_vbrc, auto_mhc_*, …) are not in enumerate.
    auto = auto_infer_layout(vmi, G=g, dtype=dt, pattern_id=pattern_id)
    champ = auto.get("champion") or {}
    cand = next((c for c in auto.get("candidates") or [] if c.get("id") == path_id), None)
    if cand is None and champ.get("id") == path_id:
        cand = champ
    if not cand:
        raise KeyError(path_id)

    path = {
        "id": cand["id"],
        "label": f"[auto] {cand.get('label') or cand['id']}",
        "status": cand.get("status") or "legal",
        "morphs": list(cand.get("morphs") or []),
        "source": "auto_infer",
        "cost_model_score": cand.get("score"),
        "cost_note": cand.get("cost_detail") or "auto argmin",
        "selected_auto": bool(cand.get("selected")),
    }
    pattern["paths"] = [deepcopy(PTOAS_CURRENT), *inferred["paths"], path]
    pattern["G"] = g
    pattern["dtype"] = dt
    return pattern, path


def validate_path(
    pattern_id: str,
    path_id: str,
    *,
    vmi_source: str | None = None,
    G: int | None = None,
    dtype: str | None = None,
) -> dict[str, Any]:
    try:
        pattern, path = _resolve_path(
            pattern_id, path_id, vmi_source=vmi_source, G=G, dtype=dtype
        )
    except KeyError:
        return {"ok": False, "errors": [f"unknown path {path_id}"], "warnings": []}
    d = validate_morphs(
        path.get("morphs", []),
        G=int(G or pattern.get("G") or 8),
        dtype=str(dtype or pattern.get("dtype") or "f32"),
    )
    return {"ok": d.ok, "errors": d.errors, "warnings": d.warnings, "path": path}


def validate_algebra_ir(
    algebra_ir: str, G: int = 8, dtype: str = "f32"
) -> dict[str, Any]:
    path_id, morphs = parse_algebra_ir(algebra_ir)
    d = validate_morphs(morphs, G=G, dtype=dtype)
    if not morphs:
        d.errors.append("layout algebra contains no morph operations")
        d.ok = False
    return {
        "ok": d.ok,
        "errors": d.errors,
        "warnings": d.warnings,
        "path_id": path_id,
        "morphs": morphs,
        "mi_ir": mi_from_morphs(morphs),
        "intent_mi_sketch": mi_from_morphs(morphs),
        "algebra_hints": emit_algebra_hints("edited", path_id or "manual", morphs),
        "layer_note": "intent MI sketch only — not compiler VPTO",
    }


def lower_path(pattern_id: str, path_id: str) -> dict[str, Any]:
    pattern, path = _resolve_path(pattern_id, path_id)
    d = validate_morphs(
        path.get("morphs", []),
        G=int(pattern.get("G") or 8),
        dtype=str(pattern.get("dtype") or "f32"),
    )
    from .enumerate import ca_cell_for_inferred

    cell = (
        ca_cell_for_inferred(pattern_id, path.get("morphs") or [])
        if path.get("source") == "inferred"
        else None
    )
    return {
        "path_id": path_id,
        "morphs": path.get("morphs", []),
        "mi_ir": path.get("mi_ir", ""),
        "intent_mi_sketch": mi_from_morphs(path.get("morphs", [])),
        "algebra_hints": emit_algebra_hints(pattern_id, path_id, path.get("morphs", [])),
        "ca_proof": ca_map.lookup_ca_proof(
            pattern_id,
            path_id,
            wave1_cell_override=cell,
            morphs=path.get("morphs") if path.get("source") == "inferred" else None,
        ),
        "vmi_source": pattern.get("vmi_source") or pattern.get("logical_ir", ""),
        "validate": {"ok": d.ok, "errors": d.errors, "warnings": d.warnings},
        "note": "Inferred/catalog intent; real VPTO from emit_vpto / compile_algebra",
    }


def infer_morphs_from_ir(ir_text: str) -> list[str]:
    found: list[str] = []
    checks = [
        (r"BRC_BLK", "Expand(brc/BRC_BLK)"),
        (r"E2B", "Expand(e2b)"),
        (r"BRC_B\d+", "Expand(brc/scalar)"),
        (r"DINTLV", "Deintlv(LSU)"),
        (r"INTLV", "Intlv(LSU)"),
        (r"PK4", "Pack(PK4)"),
        (r"UNPK4", "Unpack(UNPK4)"),
        # Part-cvt packing (P0..P3 → ui8) is the current PK4-equivalent path
        # when the template does not use an LSU PK4 dist store.
        (r'part\s*=\s*"P[0-3]"', "Pack(part/PK4)"),
        (r"vselr", "Expand(vselr)"),
        (r"vdup", "Expand(vbrc/vdup)"),
        (r"vcgmax|vcgadd|vcgmin", "ToVLane+vcg*"),
        (r"ensure_layout", "ensure_layout"),
        (r"vsstb", "ToNZ(vsstb)"),
        (r"vgather", "Gather"),
    ]
    for pat, label in checks:
        if re.search(pat, ir_text, re.I):
            found.append(label)
    return found or ["(no layout tokens matched — see raw IR)"]


def find_ptoas_bin() -> Path | None:
    import os
    import shutil

    env = os.environ.get("PTOAS_BIN")
    candidates = [
        Path(env) if env else None,
        Path("/home/happybot/projects/PTOAS-vmi/build-llvm21/tools/ptoas/ptoas"),
        Path("/home/happybot/projects/venv-ptoas-vmi-0.1.3/bin/ptoas"),
        Path.home() / "projects/venv-ptoas-vmi-0.1.3/bin/ptoas",
        Path.home() / ".local/bin/ptoas",
    ]
    for c in candidates:
        if c is not None and c.exists():
            return c
    w = shutil.which("ptoas")
    return Path(w) if w else None
