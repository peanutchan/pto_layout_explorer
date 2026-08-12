"""Fast, synchronous PTOAS VPTO emission. CA remains a separate slow job."""

from __future__ import annotations

import hashlib
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from .pipeline import (
    RUNS_DIR,
    find_ptoas_bin,
    infer_morphs_from_ir,
    parse_algebra_ir,
    preferred_expand_from_morphs,
    roundtrip_algebra,
    validate_morphs,
)


_GROUP_STORE_RE = re.compile(
    r"(?P<indent>^[ \t]*)pto\.vmi\.vstore\s+"
    r"(?P<value>%[\w.$-]+)\s*,\s*"
    r"(?P<ptr>%[\w.$-]+)\[(?P<offset>%[\w.$-]+)\]\s*,\s*"
    r"(?P<stride>%[\w.$-]+)\s*\{\s*group\s*=\s*(?P<group>\d+)\s*\}"
    r"\s*:\s*(?P<value_ty>!pto\.vmi\.vreg<[^>]+>)\s*,\s*"
    r"(?P<ptr_ty>!pto\.ptr<[^>]+>)",
    re.MULTILINE,
)

_GROUP_BROADCAST_RE = re.compile(
    r"(?P<indent>^[ \t]*)(?P<result>%[\w.$-]+)\s*=\s*"
    r"pto\.vmi\.vbrc\s+(?P<source>%[\w.$-]+)\s*"
    r"\{\s*group\s*=\s*(?P<group>\d+)\s*\}\s*"
    r":\s*(?P<source_ty>!pto\.vmi\.vreg<[^>]+>)\s*->\s*"
    r"(?P<result_ty>!pto\.vmi\.vreg<[^>]+>)",
    re.MULTILINE,
)


def _attach_group_vbrc_hint(source: str, preferred: str) -> tuple[str, int]:
    """Attach preferred_expand to each legacy-compatible grouped vbrc."""

    pattern = re.compile(
        r"(pto\.vmi\.vbrc\s+%[\w.$-]+\s*)"
        r"\{\s*group\s*=\s*(\d+)\s*\}"
    )

    def replace(match: re.Match[str]) -> str:
        return (
            f'{match.group(1)}{{group = {match.group(2)}, '
            f'preferred_expand = "{preferred}"}}'
        )

    return pattern.subn(replace, source)


def lower_algebra_to_vmi(
    vmi_source: str,
    algebra_ir: str,
    *,
    G: int = 8,
    dtype: str = "f32",
) -> dict[str, Any]:
    """Lower validated algebra intent into concrete VMI consumed by PTOAS.

    The first implementation deliberately supports only transformations that
    can be represented faithfully in the current VMI:
      * Expand(vbrc|vselr): annotate grouped vbrc.
      * MaterializeBoundary + Expand(brc|e2b): replace a grouped vbrc whose
        compact source was already group-stored with a real broadcast load.

    It refuses paths without a matching compact store instead of pretending
    comment annotations changed compiler behavior. StageSplit / residency
    morphs are left for PTOAS `layout_plan` apply (preferred path).
    """

    path_id, morphs = parse_algebra_ir(algebra_ir)
    diagnosis = validate_morphs(morphs, G=G, dtype=dtype)
    errors = list(diagnosis.errors)
    warnings = list(diagnosis.warnings)
    transforms: list[str] = []
    preferred = preferred_expand_from_morphs(morphs)
    joined = " ".join(morphs).lower()

    if not morphs:
        errors.append("layout algebra contains no morph operations")
    if "stagesplit" in joined:
        transforms.append(
            "StageSplit: applied by PTOAS layout_plan (vecscope cut)"
        )
    if preferred == "brc" and G != 1:
        errors.append(
            f"Expand({G},brc) requests BRC_BLK, but current PTOAS only has "
            "direct BRC_B* for the full-vector G=1 case. Use Expand(8,e2b) "
            "for current ISA, or add BRC_BLK lowering."
        )
    if preferred not in (None, "brc", "e2b", "vbrc", "vselr"):
        errors.append(f"unsupported preferred expand strategy: {preferred}")

    lowered = vmi_source
    if not errors and preferred in ("brc", "e2b"):
        if "materializeboundary" not in joined:
            errors.append(
                f"Expand({preferred}) from a register compact value requires "
                "MaterializeBoundary"
            )
        else:
            stores = {
                (m.group("value"), int(m.group("group"))): m.groupdict()
                for m in _GROUP_STORE_RE.finditer(lowered)
            }
            rewrite_count = 0

            def replace_broadcast(match: re.Match[str]) -> str:
                nonlocal rewrite_count
                key = (match.group("source"), int(match.group("group")))
                store = stores.get(key)
                if not store:
                    return match.group(0)
                rewrite_count += 1
                indent = match.group("indent")
                return (
                    f'{indent}pto.mem_bar "VST_VLD"\n'
                    f'{indent}{match.group("result")} = pto.vmi.vload '
                    f'{store["ptr"]}[{store["offset"]}], {store["stride"]} '
                    f'{{dist_mode = "brc", group = {match.group("group")}, '
                    f'preferred_expand = "{preferred}"}}\n'
                    f'{indent}    : {store["ptr_ty"]} -> '
                    f'{match.group("result_ty")}'
                )

            lowered = _GROUP_BROADCAST_RE.sub(replace_broadcast, lowered)
            if rewrite_count == 0:
                errors.append(
                    "MaterializeBoundary lowering found no grouped vbrc whose "
                    "source has a matching compact group store"
                )
            else:
                transforms.append(
                    f"rewrote {rewrite_count} compact-store/group-vbrc pair(s) "
                    f"to broadcast load preferred_expand={preferred}"
                )
    elif not errors and preferred in ("vbrc", "vselr"):
        lowered, count = _attach_group_vbrc_hint(lowered, preferred)
        if count == 0:
            errors.append(
                f"Expand({preferred}) lowering found no grouped pto.vmi.vbrc"
            )
        else:
            transforms.append(
                f"attached preferred_expand={preferred} to {count} grouped vbrc op(s)"
            )

    return {
        "ok": not errors,
        "path_id": path_id,
        "morphs": morphs,
        "preferred_expand": preferred,
        "errors": errors,
        "warnings": warnings,
        "transforms": transforms,
        "vmi_source": lowered,
    }


def morphs_to_layout_plan_text(
    morphs: list[str],
    *,
    preferred_expand: str | None,
    G: int = 8,
    source: str = "override",
    residency: str | None = None,
    materialize_scope: str | None = None,
    split_axis: str | None = None,
    split_factor: int | None = None,
) -> str:
    """Serialize explorer morphs into the PTOAS layout-plan text contract."""

    joined = " ".join(morphs)
    low = joined.lower()
    materialize = "MaterializeBoundary" in joined or (
        preferred_expand in ("e2b", "brc")
    )
    stage_split = "stagesplit" in low or (
        materialize_scope == "stage" if materialize_scope else False
    )

    # Derive residency from morphs when not explicit.
    res = (residency or "").lower()
    scope = (materialize_scope or "").lower()
    axis = split_axis or ""
    factor = split_factor or 0
    if not res:
        for morph in morphs:
            m = morph.strip()
            if m.startswith("Split("):
                res = "split"
                # Split(i_mhc,2)@outer
                try:
                    inside = m[m.find("(") + 1 : m.find(")")]
                    parts = [p.strip() for p in inside.split(",")]
                    axis = axis or parts[0]
                    fpart = parts[1] if len(parts) > 1 else "0"
                    if fpart.lower().startswith("b="):
                        fpart = fpart.split("=", 1)[1]
                    factor = factor or int(fpart)
                except Exception:
                    pass
                if "@" in m and not scope:
                    scope = m.split("@", 1)[1].strip().lower()
            elif m.startswith("MaterializeBoundary"):
                res = res or "materialize"
                if "@" in m and not scope:
                    scope = m.split("@", 1)[1].strip().lower()
            elif m.startswith("StageSplit"):
                res = res or "materialize"
                stage_split = True
                scope = scope or "stage"
            elif m.startswith("KeepLive") and not res:
                res = "keeplive"
    if res == "materialize":
        materialize = True
        scope = scope or ("stage" if stage_split else "vf")
    if res == "split":
        materialize = True
        scope = scope or "outer"
    if res == "keeplive":
        materialize = False
        stage_split = False

    lines = [
        "version: 1",
        f"source: {source}",
        f"preferred_expand: {preferred_expand or ''}",
        f"group: {G}",
        f"materialize_boundary: {'true' if materialize else 'false'}",
        f"stage_split: {'true' if stage_split else 'false'}",
    ]
    if res:
        lines.append(f"residency: {res}")
    if scope:
        lines.append(f"materialize_scope: {scope}")
    if axis:
        lines.append(f"split_axis: {axis}")
    if factor:
        lines.append(f"split_factor: {factor}")
    lines.append(f"morphs: {' -> '.join(morphs)}")
    lines.append("")
    return "\n".join(lines)


def compile_algebra_vpto(
    vmi_source: str,
    algebra_ir: str,
    pattern_id: str = "custom",
    *,
    G: int = 8,
    dtype: str = "f32",
) -> dict[str, Any]:
    """Validate algebra, then compile via PTOAS override layout plan (no regex rewrite)."""

    path_id, morphs = parse_algebra_ir(algebra_ir)
    diagnosis = validate_morphs(morphs, G=G, dtype=dtype)
    errors = list(diagnosis.errors)
    warnings = list(diagnosis.warnings)
    preferred = preferred_expand_from_morphs(morphs)
    if not morphs:
        errors.append("layout algebra contains no morph operations")
    if "stagesplit" in " ".join(morphs).lower():
        # Informational only — StageSplit is Legal and applied by PTOAS.
        pass
    if preferred == "brc" and G != 1:
        errors.append(
            f"Expand({G},brc) requests BRC_BLK, but current PTOAS only has "
            "direct BRC_B* for the full-vector G=1 case. Use Expand(8,e2b) "
            "for current ISA, or add BRC_BLK lowering."
        )
    if preferred not in (None, "brc", "e2b", "vbrc", "vselr"):
        errors.append(f"unsupported preferred expand strategy: {preferred}")
    if errors:
        return {
            "ok": False,
            "compiled": False,
            "path_id": path_id,
            "morphs": morphs,
            "preferred_expand": preferred,
            "errors": errors,
            "warnings": warnings,
            "transforms": [],
            "vmi_source": vmi_source,
            "vpto": "",
            "diagnostics": "\n".join(errors),
            "roundtrip": None,
            "compiler_input_kind": "ptoas-layout-plan-override",
        }

    plan_text = morphs_to_layout_plan_text(
        morphs, preferred_expand=preferred, G=G, source="override"
    )
    emitted = emit_vpto(
        vmi_source,
        f"{pattern_id}__{path_id or 'manual'}",
        layout_mode="override",
        layout_plan_text=plan_text,
    )
    inferred = emitted.get("inferred_morphs") or []
    roundtrip = (
        roundtrip_algebra(morphs, inferred) if emitted.get("ok") else None
    )
    result = {
        "ok": bool(emitted.get("ok")),
        "compiled": bool(emitted.get("ok")),
        "path_id": path_id,
        "morphs": morphs,
        "preferred_expand": preferred,
        "errors": errors,
        "warnings": warnings,
        "transforms": [
            "applied via PTOAS --vmi-layout-mode=override "
            "(compiler-owned layout plan; no explorer regex rewrite)"
        ],
        "vmi_source": vmi_source,
        "layout_plan_text": plan_text,
        "layout_plan": emitted.get("layout_plan"),
        "assigned_vmi": emitted.get("assigned_vmi"),
        **{k: v for k, v in emitted.items() if k not in {"ok"}},
        "roundtrip": roundtrip,
        "contract_ok": bool(roundtrip and roundtrip.get("ok")),
        "compiler_input_kind": "ptoas-layout-plan-override",
    }
    if result.get("assigned_vmi") and result.get("vpto"):
        from . import anchors as _anchors

        result["vmi_vpto_trace"] = _anchors.correlate_assigned_to_vpto(
            result["assigned_vmi"], result["vpto"]
        )
    return result


def compile_dual_path_vpto(
    vmi_source: str,
    pattern_id: str = "custom",
    *,
    plan_mode: str = "auto",
    layout_plan_text: str | None = None,
) -> dict[str, Any]:
    """Compile the same VMI with legacy and plan-driven PTOAS lanes."""

    if plan_mode not in ("auto", "override"):
        raise ValueError("plan_mode must be auto or override")
    if plan_mode == "override" and not layout_plan_text:
        return {
            "ok": False,
            "diagnostics": "override lane requires layout_plan_text",
            "legacy": None,
            "plan": None,
        }

    legacy = emit_vpto(
        vmi_source, f"{pattern_id}__legacy", layout_mode="legacy"
    )
    plan = emit_vpto(
        vmi_source,
        f"{pattern_id}__plan_{plan_mode}",
        layout_mode=plan_mode,
        layout_plan_text=layout_plan_text,
    )
    return {
        "ok": bool(legacy.get("ok") and plan.get("ok")),
        "legacy": legacy,
        "plan": plan,
        "plan_mode": plan_mode,
        "diff": {
            "legacy_has_e2b": "E2B" in (legacy.get("vpto") or ""),
            "plan_has_e2b": "E2B" in (plan.get("vpto") or ""),
            "legacy_has_vselr": "vselr" in (legacy.get("vpto") or ""),
            "plan_has_vselr": "vselr" in (plan.get("vpto") or ""),
            "vpto_identical": (legacy.get("vpto") or "") == (plan.get("vpto") or ""),
        },
    }


def emit_vpto(
    vmi_source: str,
    pattern_id: str = "custom",
    preferred_expand: str | None = None,
    *,
    layout_mode: str = "legacy",
    layout_plan_text: str | None = None,
) -> dict[str, Any]:
    from .pipeline import inject_algebra_hints_into_vmi

    # Prefer compiler-owned layout modes. Module-attr hint remains for legacy
    # callers that only pass preferred_expand without a structured plan.
    if preferred_expand and layout_mode == "legacy":
        vmi_source = inject_algebra_hints_into_vmi(vmi_source, preferred_expand)
    ptoas = find_ptoas_bin()
    compiler_stamp = "missing"
    if ptoas:
        stamp_path = ptoas
        if "build-llvm21" in str(ptoas):
            candidate = (
                ptoas.parents[2]
                / "python/ptoas/mlir/_mlir_libs/libPTOASCompiler.so"
            )
            if candidate.exists():
                stamp_path = candidate
        compiler_stamp = f"{ptoas}:{stamp_path.stat().st_mtime_ns}"
    digest = hashlib.sha256(
        (
            vmi_source
            + "\0"
            + compiler_stamp
            + "\0"
            + layout_mode
            + "\0"
            + (layout_plan_text or "")
            + "\0"
            + (preferred_expand or "")
        ).encode()
    ).hexdigest()[:16]
    outdir = RUNS_DIR / "emit" / digest
    outdir.mkdir(parents=True, exist_ok=True)
    source_path = outdir / f"{pattern_id}.pto"
    output_path = outdir / f"{pattern_id}.vpto"
    plan_path = outdir / f"{pattern_id}.layout_plan.txt"
    assigned_path = outdir / f"{pattern_id}.assigned.mlir"
    if layout_plan_text is not None:
        plan_path.write_text(layout_plan_text)
    if not source_path.exists() or source_path.read_text() != vmi_source:
        source_path.write_text(vmi_source)

    # Source hash makes page-load emission effectively instant after first run.
    if (
        output_path.exists()
        and output_path.stat().st_mtime >= source_path.stat().st_mtime
        and (layout_mode == "legacy" or plan_path.exists())
    ):
        text = output_path.read_text()
        return {
            "ok": True,
            "cached": True,
            "elapsed_ms": 0,
            "vpto": text,
            "inferred_morphs": infer_morphs_from_ir(text),
            "diagnostics": "",
            "preferred_expand": preferred_expand,
            "layout_mode": layout_mode,
            "layout_plan": plan_path.read_text() if plan_path.exists() else None,
            "assigned_vmi": (
                assigned_path.read_text() if assigned_path.exists() else None
            ),
            "artifacts": {
                "source": str(source_path),
                "vpto": str(output_path),
                "layout_plan": str(plan_path) if plan_path.exists() else None,
                "assigned_vmi": str(assigned_path) if assigned_path.exists() else None,
            },
        }

    if not ptoas:
        return {
            "ok": False,
            "cached": False,
            "elapsed_ms": 0,
            "vpto": "",
            "inferred_morphs": [],
            "diagnostics": "ptoas binary not found",
            "preferred_expand": preferred_expand,
            "layout_mode": layout_mode,
        }

    if layout_mode == "override" and not layout_plan_text:
        return {
            "ok": False,
            "cached": False,
            "elapsed_ms": 0,
            "vpto": "",
            "inferred_morphs": [],
            "diagnostics": "override mode requires layout_plan_text",
            "preferred_expand": preferred_expand,
            "layout_mode": layout_mode,
        }

    cmd = [
        str(ptoas),
        "--pto-arch=a5",
        "--pto-backend=vpto",
        "--emit-vpto",
        f"--vmi-layout-mode={layout_mode}",
    ]
    if layout_mode in ("auto", "override"):
        cmd.extend(
            [
                f"--dump-vmi-layout-plan={plan_path}",
                f"--dump-assigned-vmi={assigned_path}",
            ]
        )
    if layout_mode == "override":
        cmd.append(f"--vmi-layout-plan-file={plan_path}")
    cmd.extend(["-o", str(output_path), str(source_path)])
    started = time.monotonic()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "cached": False,
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "vpto": "",
            "inferred_morphs": [],
            "diagnostics": "ptoas --emit-vpto timed out after 120s",
            "preferred_expand": preferred_expand,
            "layout_mode": layout_mode,
        }
    elapsed_ms = int((time.monotonic() - started) * 1000)
    diagnostics = "\n".join(x for x in (proc.stdout, proc.stderr) if x).strip()
    text = output_path.read_text() if proc.returncode == 0 and output_path.exists() else ""
    return {
        "ok": proc.returncode == 0,
        "cached": False,
        "elapsed_ms": elapsed_ms,
        "vpto": text,
        "inferred_morphs": infer_morphs_from_ir(text) if text else [],
        "diagnostics": diagnostics,
        "command": cmd,
        "preferred_expand": preferred_expand,
        "layout_mode": layout_mode,
        "layout_plan": plan_path.read_text() if plan_path.exists() else layout_plan_text,
        "assigned_vmi": (
            assigned_path.read_text() if assigned_path.exists() else None
        ),
        "artifacts": {
            "source": str(source_path),
            "vpto": str(output_path),
            "layout_plan": str(plan_path) if plan_path.exists() else None,
            "assigned_vmi": str(assigned_path) if assigned_path.exists() else None,
        },
    }
