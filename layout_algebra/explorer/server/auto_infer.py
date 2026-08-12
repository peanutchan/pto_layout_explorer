"""Auto layout-inference: enumerate Legal residency witnesses, score, argmin.

This is the explorer-side L1∩L2∩L3 stack for v1:
  facts → Legal witnesses → TargetCaps soft cost (incl. membar) → champion plan

PTOAS `inferLayoutPlan` should agree on the same champion for locked fixtures.
"""

from __future__ import annotations

import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

_SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from cost_model import load_caps, score_residency_witnesses  # type: ignore  # noqa: E402

from .compiler import morphs_to_layout_plan_text
from .enumerate import VMIFacts, analyze_vmi


@dataclass
class Witness:
    id: str
    label: str
    morphs: list[str]
    residency: str
    materialize_scope: str = ""
    split_axis: str = ""
    split_factor: int = 0
    preferred_expand: str = ""
    status: str = "legal"  # legal | missing_lowering | proposed
    notes: list[str] = field(default_factory=list)
    # Cost inputs
    expand_kind: str = ""  # vbrc|vselr|e2b|brc|none
    extra_vf: int = 0
    n_boundary: int = 0
    trip_inner: int = 1
    vrf_live_tiles: int = 1
    applyable: bool = True


def _detect_mix_spill(vmi: str) -> dict[str, Any]:
    """Heuristic: nested scf.for with vload/vmula/vstore on same ptr."""
    has_nested = bool(
        re.search(
            r"scf\.for[\s\S]+?scf\.for[\s\S]+?pto\.vmi\.vmula[\s\S]+?pto\.vmi\.vstore",
            vmi,
            re.I,
        )
    )
    # Constant trip hints
    mhc = 4
    chunks = 8
    for m in re.finditer(
        r"%c(\d+)\s*=\s*arith\.constant\s+(\d+)\s*:\s*index", vmi
    ):
        val = int(m.group(2))
        # Prefer small MHC-like extents
        if val in (2, 4, 8, 16) and "mhc" in m.group(0).lower():
            mhc = val
    # Outer/inner extents from scf.for ... to %cN
    bounds = [int(x) for x in re.findall(r"scf\.for\s+%\w+\s*=\s*%\w+\s+to\s+%c(\d+)", vmi)]
    # Also match `to %c4` style via constant SSA — fall back to parsing `to %c4`
    to_consts = re.findall(
        r"scf\.for\s+%[^ ]+\s*=\s*%[^ ]+\s+to\s+%(c\d+)", vmi
    )
    const_map = {
        m.group(1): int(m.group(2))
        for m in re.finditer(
            r"%(c\d+)\s*=\s*arith\.constant\s+(\d+)\s*:\s*index", vmi
        )
    }
    trips: list[int] = []
    for name in to_consts:
        if name in const_map:
            trips.append(const_map[name])
    if len(trips) >= 2:
        mhc, chunks = trips[0], trips[1]
    elif len(trips) == 1:
        mhc = trips[0]
    return {
        "has_mix_spill": has_nested,
        "mhc": mhc,
        "chunks": chunks,
    }


def enumerate_residency_witnesses(
    vmi_source: str,
    *,
    G: int | None = None,
    dtype: str | None = None,
) -> tuple[VMIFacts, list[Witness]]:
    facts = analyze_vmi(vmi_source)
    g = G or facts.primary_G or 8
    mix = _detect_mix_spill(vmi_source)
    out: list[Witness] = []

    # --- MHC reducer residency ---
    if mix["has_mix_spill"] and not facts.has_group_vbrc:
        mhc, chunks = mix["mhc"], mix["chunks"]
        out.append(
            Witness(
                id="auto_mhc_keeplive",
                label="KeepLive (hoist mix-acc)",
                morphs=["KeepLive"],
                residency="keeplive",
                n_boundary=0,
                trip_inner=chunks,
                vrf_live_tiles=1,
                expand_kind="none",
            )
        )
        out.append(
            Witness(
                id="auto_mhc_inner",
                label="MaterializeBoundary@inner",
                morphs=["MaterializeBoundary@inner"],
                residency="materialize",
                materialize_scope="inner",
                n_boundary=mhc * chunks,
                trip_inner=chunks,
                vrf_live_tiles=1,
                expand_kind="none",
                notes=["per-chunk ST/LD + mem_bar"],
            )
        )
        for B in (2, 4):
            if mhc % B != 0:
                continue
            n_outer = mhc // B
            out.append(
                Witness(
                    id=f"auto_mhc_split_b{B}",
                    label=f"Split(i_mhc,{B})@outer",
                    morphs=[f"Split(i_mhc,{B})@outer"],
                    residency="split",
                    materialize_scope="outer",
                    split_axis="i_mhc",
                    split_factor=B,
                    n_boundary=n_outer,
                    trip_inner=chunks,
                    vrf_live_tiles=B,
                    expand_kind="none",
                )
            )
        return facts, out

    # --- Quant / compact→expand family ---
    if facts.has_group_reduce or facts.has_group_vbrc or facts.has_group_store:
        pack = ["Pack(PK4)"] if facts.needs_pack else []
        if facts.has_group_vbrc or facts.has_group_reduce:
            out.append(
                Witness(
                    id="auto_keeplive_vbrc",
                    label=f"KeepLive + Expand({g},vbrc)",
                    morphs=[f"Compact({g})", f"Expand({g},vbrc)", "KeepLive", *pack],
                    residency="keeplive",
                    preferred_expand="vbrc",
                    expand_kind="vbrc",
                    applyable=bool(facts.has_group_vbrc or facts.has_group_reduce),
                )
            )
            out.append(
                Witness(
                    id="auto_keeplive_vselr",
                    label=f"KeepLive + Expand({g},vselr)",
                    morphs=[f"Compact({g})", f"Expand({g},vselr)", "KeepLive", *pack],
                    residency="keeplive",
                    preferred_expand="vselr",
                    expand_kind="vselr",
                    applyable=bool(facts.has_group_vbrc),
                )
            )
        can_mat = facts.has_group_store and facts.has_group_vbrc
        out.append(
            Witness(
                id="auto_materialize_e2b_vf",
                label=f"MaterializeBoundary@vf + Expand({g},e2b)",
                morphs=[
                    f"Compact({g})",
                    "MaterializeBoundary@vf",
                    f"Expand({g},e2b)",
                    *pack,
                ],
                residency="materialize",
                materialize_scope="vf",
                preferred_expand="e2b",
                expand_kind="e2b",
                n_boundary=1,
                applyable=can_mat,
                notes=[] if can_mat else ["needs grouped vstore+vbrc pair"],
                status="legal" if can_mat else "missing_lowering",
            )
        )
        out.append(
            Witness(
                id="auto_stagesplit_e2b",
                label=f"StageSplit + Expand({g},e2b)",
                morphs=[
                    f"Compact({g})",
                    "StageSplit",
                    "MaterializeBoundary@stage",
                    f"Expand({g},e2b)",
                    *pack,
                ],
                residency="materialize",
                materialize_scope="stage",
                preferred_expand="e2b",
                expand_kind="e2b",
                extra_vf=1,
                n_boundary=1,
                applyable=can_mat,
                status="legal" if can_mat else "missing_lowering",
            )
        )
        if g != 1:
            out.append(
                Witness(
                    id="auto_materialize_brc",
                    label=f"MaterializeBoundary@vf + Expand({g},brc)",
                    morphs=[
                        f"Compact({g})",
                        "MaterializeBoundary@vf",
                        f"Expand({g},brc)",
                        *pack,
                    ],
                    residency="materialize",
                    materialize_scope="vf",
                    preferred_expand="brc",
                    expand_kind="brc",
                    status="missing_lowering",
                    applyable=False,
                    notes=[f"Expand({g},brc)/BRC_BLK not lowered"],
                )
            )

    if not out:
        out.append(
            Witness(
                id="auto_identity",
                label="KeepLive (no layout obligation)",
                morphs=["KeepLive"],
                residency="keeplive",
                expand_kind="none",
            )
        )
    return facts, out


def auto_infer_layout(
    vmi_source: str,
    *,
    G: int | None = None,
    dtype: str | None = None,
    pattern_id: str = "custom",
    caps_path: Path | None = None,
) -> dict[str, Any]:
    """Enumerate → score → argmin. Returns champion plan + candidate table."""
    facts, witnesses = enumerate_residency_witnesses(
        vmi_source, G=G, dtype=dtype
    )
    caps = load_caps(caps_path)
    scored_rows = score_residency_witnesses(
        caps,
        [
            {
                "id": w.id,
                "expand_kind": w.expand_kind,
                "extra_vf": w.extra_vf,
                "n_boundary": w.n_boundary,
                "vrf_live_tiles": w.vrf_live_tiles,
                "status": w.status,
                "applyable": w.applyable,
            }
            for w in witnesses
        ],
    )
    score_by_id = {r["id"]: r for r in scored_rows}

    candidates: list[dict[str, Any]] = []
    for w in witnesses:
        sc = score_by_id.get(w.id, {})
        candidates.append(
            {
                **asdict(w),
                "score": sc.get("score"),
                "cost_detail": sc.get("detail", ""),
                "selected": False,
            }
        )

    legal = [
        c
        for c in candidates
        if c["status"] == "legal" and c["applyable"] and c["score"] is not None
    ]
    champion = min(legal, key=lambda c: c["score"]) if legal else None
    if champion:
        for c in candidates:
            c["selected"] = c["id"] == champion["id"]

    plan_text = None
    morphs: list[str] = []
    if champion:
        morphs = list(champion["morphs"])
        plan_text = morphs_to_layout_plan_text(
            morphs,
            preferred_expand=champion.get("preferred_expand") or None,
            G=G or facts.primary_G or 8,
            source="auto",
            residency=champion.get("residency"),
            materialize_scope=champion.get("materialize_scope") or None,
            split_axis=champion.get("split_axis") or None,
            split_factor=champion.get("split_factor") or None,
        )

    return {
        "pattern_id": pattern_id,
        "facts": {
            "groups": facts.groups,
            "primary_G": G or facts.primary_G,
            "has_group_reduce": facts.has_group_reduce,
            "has_group_store": facts.has_group_store,
            "has_group_vbrc": facts.has_group_vbrc,
            "needs_pack": facts.needs_pack,
            "mix_spill": _detect_mix_spill(vmi_source),
        },
        "candidates": candidates,
        "champion_id": champion["id"] if champion else None,
        "champion": champion,
        "morphs": morphs,
        "layout_plan_text": plan_text,
        "note": (
            "Auto L1∩L2∩L3: Legal residency witnesses scored under TargetCaps "
            "(incl. w_membar·N_boundary). Champion becomes layout_plan source=auto."
        ),
    }
