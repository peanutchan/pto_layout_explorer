"""Online layout-algebra enumerator from pto.vmi DSL.

User input is VMI only. Candidates are derived from detected layout obligations
plus ISA / current-PTOAS legality rules — not from hardcoded gallery path lists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class VMIFacts:
    groups: list[int] = field(default_factory=list)
    has_group_reduce: bool = False
    has_group_store: bool = False
    has_group_vbrc: bool = False
    has_group_broadcast_load: bool = False
    has_e2b_load: bool = False
    has_brc_load: bool = False
    has_vselr: bool = False
    has_pack_pk4: bool = False
    has_part_pack: bool = False
    has_ui8_store: bool = False
    has_deintlv: bool = False
    has_intlv: bool = False
    has_vsstb: bool = False
    dtype_hint: str | None = None

    @property
    def primary_G(self) -> int | None:
        return self.groups[0] if self.groups else None

    @property
    def needs_expand(self) -> bool:
        return self.has_group_vbrc or self.has_group_broadcast_load or (
            self.has_group_reduce and self.has_group_store
        )

    @property
    def needs_pack(self) -> bool:
        return self.has_pack_pk4 or self.has_part_pack or self.has_ui8_store


def analyze_vmi(vmi_source: str) -> VMIFacts:
    """Extract layout obligations from a pto.vmi module."""
    text = vmi_source or ""
    facts = VMIFacts()

    groups = [
        int(x)
        for x in re.findall(
            r"(?:group|num_groups)\s*=\s*(\d+)", text, flags=re.I
        )
    ]
    # Prefer unique groups, largest first (quant graphs usually G=8).
    facts.groups = sorted(set(groups), reverse=True)

    facts.has_group_reduce = bool(
        re.search(r"pto\.vmi\.vc(?:max|min|add|sum)\b[^{]*\{[^}]*group\s*=", text)
        or re.search(r"pto\.vmi\.group_reduce", text)
    )
    facts.has_group_store = bool(
        re.search(r"pto\.vmi\.vstore\b[^{]*\{[^}]*group\s*=", text)
    )
    facts.has_group_vbrc = bool(
        re.search(r"pto\.vmi\.vbrc\b[^{]*\{[^}]*group\s*=", text)
        or re.search(r"pto\.vmi\.group_broadcast\b", text)
    )
    facts.has_group_broadcast_load = bool(
        re.search(r"pto\.vmi\.group_broadcast_load\b", text)
        or re.search(
            r"pto\.vmi\.vload\b[^{]*\{[^}]*dist_mode\s*=\s*\"(?:brc|e2b)\"", text
        )
    )
    facts.has_e2b_load = bool(re.search(r'dist(?:_mode)?\s*=\s*"e2b"', text, re.I))
    facts.has_brc_load = bool(re.search(r'dist(?:_mode)?\s*=\s*"brc"', text, re.I))
    facts.has_vselr = bool(re.search(r"\bvselr\b", text, re.I))
    facts.has_pack_pk4 = bool(re.search(r"PK4|pack\s*=\s*\"?PK4", text, re.I))
    facts.has_part_pack = bool(re.search(r'part\s*=\s*"P[0-3]"', text))
    facts.has_ui8_store = bool(
        re.search(r"pto\.vmi\.vstore\b[^:]*:\s*!pto\.vmi\.vreg<\d+xui8>", text)
        or re.search(r"!pto\.ptr<ui8", text)
    )
    facts.has_deintlv = bool(re.search(r"d?intlv|DINTLV", text, re.I))
    facts.has_intlv = bool(re.search(r"(?<!d)intlv|INTLV", text, re.I))
    facts.has_vsstb = bool(re.search(r"vsstb|ToNZ", text, re.I))

    if re.search(r"\bbf16\b", text):
        facts.dtype_hint = "bf16"
    elif re.search(r"\bf16\b", text):
        facts.dtype_hint = "f16"
    elif re.search(r"\bf32\b", text):
        facts.dtype_hint = "f32"
    return facts


def _pack_tail(facts: VMIFacts) -> list[str]:
    return ["Pack(PK4)"] if facts.needs_pack else []


def _validate_status(morphs: list[str], G: int, dtype: str) -> tuple[str, list[str]]:
    """Return (status, notes) using current-ISA / PTOAS capability rules."""
    notes: list[str] = []
    joined = " ".join(morphs).lower()
    if "masked_recompute" in joined:
        return "missing_lowering", ["Expand(masked_recompute) has no PTOAS lowering"]
    if "proposed" in joined:
        return "proposed_hw", ["proposed HW — not current ISA"]
    if "stagesplit" in joined:
        return "legal", []
    if re.search(r"expand\(\s*\d+\s*,\s*brc\)", joined) and G != 1:
        return "missing_lowering", [
            f"Expand({G},brc)/BRC_BLK not lowered in current PTOAS (G=1 BRC_B* only)"
        ]
    if "expand" in joined and "e2b" in joined and "materializeboundary" not in joined:
        return "missing_lowering", [
            "Expand(e2b) from register compact requires MaterializeBoundary"
        ]
    if "vselr" in joined:
        notes.append("Expand(vselr): partial_legalize on some stacks")
        return "partial_legalize", notes
    if "vbrc" in joined and "materializeboundary" not in joined:
        notes.append(
            "Expand(vbrc): prefers slots=1 + vdup when preferred_expand=vbrc"
        )
        return "partial_legalize", notes
    if "bf16" in dtype.lower() and "tovlane" in joined:
        notes.append("bf16 + ToVLane/vcg*: may be illegal on A5")
    return "legal", notes


def enumerate_candidates(
    vmi_source: str,
    *,
    G: int | None = None,
    dtype: str | None = None,
    pattern_id: str = "custom",
) -> dict[str, Any]:
    """Infer Legal (and explicitly illegal) morph candidates from VMI."""
    facts = analyze_vmi(vmi_source)
    g = G or facts.primary_G or 8
    dt = dtype or facts.dtype_hint or "f32"

    space_bits: list[str] = []
    if facts.has_group_reduce or facts.has_group_store or facts.has_group_vbrc:
        space_bits.append(f"compact(G={g})")
    if facts.needs_expand:
        space_bits.append(f"expand(G={g})")
    if facts.needs_pack:
        space_bits.append("pack")
    if facts.has_deintlv or facts.has_intlv:
        space_bits.append("intlv/deintlv")
    if facts.has_vsstb:
        space_bits.append("nz")
    layout_space = " → ".join(space_bits) if space_bits else "identity / as-is"

    raw: list[dict[str, Any]] = []

    def add(
        path_id: str,
        label: str,
        morphs: list[str],
        *,
        default_compare: bool = False,
        cost_hint: float | None = None,
    ) -> None:
        status, notes = _validate_status(morphs, g, dt)
        raw.append(
            {
                "id": path_id,
                "label": label,
                "status": status,
                "morphs": morphs,
                "source": "inferred",
                "default_compare": default_compare,
                "cost_hint": cost_hint,
                "cost_note": "; ".join(notes) if notes else "inferred from VMI + ISA rules",
                "infer_notes": notes,
            }
        )

    pack = _pack_tail(facts)

    # --- Compact ↔ Expand family ---
    if facts.has_group_reduce or facts.has_group_vbrc or facts.has_group_store:
        # KeepLive register expands (no UB reload).
        if facts.has_group_vbrc or facts.has_group_reduce:
            add(
                "infer_keeplive_vbrc",
                f"KeepLive + Expand({g},vbrc)",
                [f"Compact({g})", f"Expand({g},vbrc)", "KeepLive", *pack],
                default_compare=True,
                cost_hint=8.0,
            )
            add(
                "infer_keeplive_vselr",
                f"KeepLive + Expand({g},vselr)",
                [f"Compact({g})", f"Expand({g},vselr)", "KeepLive", *pack],
                cost_hint=34.0,
            )

        # Materialize + LSU expand when a compact group store already exists
        # (or can be introduced — still propose; rewriter needs the store).
        if facts.has_group_store or facts.has_group_vbrc:
            add(
                "infer_materialize_e2b",
                f"Materialize + Expand({g},e2b)",
                [
                    f"Compact({g})",
                    "MaterializeBoundary",
                    f"Expand({g},e2b)",
                    "KeepLive",
                    *pack,
                ],
                default_compare=True,
                cost_hint=46.0,
            )
            add(
                "infer_materialize_brc",
                f"Materialize + Expand({g},brc)",
                [
                    f"Compact({g})",
                    "MaterializeBoundary",
                    f"Expand({g},brc)",
                    "KeepLive",
                    *pack,
                ],
                cost_hint=46.0,
            )
            add(
                "infer_stagesplit_e2b",
                f"StageSplit + Materialize + Expand({g},e2b)",
                [
                    f"Compact({g})",
                    "StageSplit",
                    "MaterializeBoundary@stage",
                    f"Expand({g},e2b)",
                    *pack,
                ],
                default_compare=True,
                cost_hint=65.0,
            )

        # Explicitly surface known-illegal / proposed so the table teaches the
        # rule system rather than hiding missing lowerings.
        add(
            "infer_masked_recompute",
            f"Expand({g},masked_recompute)",
            [f"Compact({g})", f"Expand({g},masked_recompute)"],
        )
        add(
            "infer_proposed_vgroup_bcast",
            "proposed vgroup_bcast",
            [f"Compact({g})", f"Expand({g},proposed_vgroup_bcast)"],
            cost_hint=2.0,
        )

    # Already-dist loads in the input: keep as identity-ish expand evidence.
    if facts.has_e2b_load and not any(p["id"] == "infer_materialize_e2b" for p in raw):
        add(
            "infer_existing_e2b",
            "existing E2B load in VMI",
            [f"Expand({g},e2b)", *pack],
            default_compare=True,
        )

    # Interleave / NZ families when ops are present.
    if facts.has_deintlv or facts.has_intlv:
        add(
            "infer_intlv_pair",
            "Deintlv / Intlv pair",
            ["Deintlv(LSU)", "KeepLive", "Intlv(LSU)"],
            cost_hint=10.0,
        )
    if facts.has_vsstb:
        add("infer_tonz", "ToNZ(vsstb)", ["ToNZ"], cost_hint=12.0)

    if not raw:
        add(
            "infer_identity",
            "as-is (no compact/expand obligation detected)",
            ["KeepLive"],
            default_compare=True,
            cost_hint=0.0,
        )

    # Attach algebra IR + mi sketch later in pipeline scoring.
    return {
        "facts": {
            "groups": facts.groups,
            "primary_G": g,
            "dtype_hint": dt,
            "has_group_reduce": facts.has_group_reduce,
            "has_group_store": facts.has_group_store,
            "has_group_vbrc": facts.has_group_vbrc,
            "has_group_broadcast_load": facts.has_group_broadcast_load,
            "has_e2b_load": facts.has_e2b_load,
            "has_brc_load": facts.has_brc_load,
            "needs_expand": facts.needs_expand,
            "needs_pack": facts.needs_pack,
        },
        "layout_space": layout_space,
        "paths": raw,
        "pattern_id": pattern_id,
        "note": (
            "Candidates inferred from VMI layout obligations + ISA/PTOAS rules. "
            "Gallery JSON is not the source of the path list."
        ),
    }


# Morph-signature → historical wave-1 CA cell (optional evidence attach).
_MORPH_CA_HINTS: dict[str, dict[str, str]] = {
    "Q-VMI-01": {
        "materialize+e2b": "per_token__compact_st_brc_e2b_ld__G8",
        "keeplive+vbrc": "per_token__keeplive_vbrc__G8",
        "keeplive+vselr": "per_token__keeplive_vselr__G8",
        "stagesplit+e2b": "per_token__split_vf__G8",
    },
    "Q-VMI-03": {
        "materialize+e2b": "cast_back__compact_st_brc_e2b_ld__G8",
        "keeplive+vbrc": "cast_back__keeplive_vbrc__G8",
        "keeplive+vselr": "cast_back__keeplive_vselr__G8",
        "e2b": "cast_back__compact_st_brc_e2b_ld__G8",
    },
}


def morph_signature(morphs: list[str]) -> str:
    joined = " ".join(morphs).lower()
    if "stagesplit" in joined and "e2b" in joined:
        return "stagesplit+e2b"
    if "materializeboundary" in joined and "e2b" in joined:
        return "materialize+e2b"
    if "materializeboundary" in joined and "brc" in joined:
        return "materialize+brc"
    if "vselr" in joined:
        return "keeplive+vselr"
    if "vbrc" in joined:
        return "keeplive+vbrc"
    if "e2b" in joined:
        return "e2b"
    if "brc" in joined:
        return "brc"
    return "other"


def ca_cell_for_inferred(pattern_id: str, morphs: list[str]) -> str | None:
    hints = _MORPH_CA_HINTS.get(pattern_id) or {}
    return hints.get(morph_signature(morphs))
