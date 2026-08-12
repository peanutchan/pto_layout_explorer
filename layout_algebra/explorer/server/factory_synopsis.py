"""Human-readable wave-1 factory synopsis for explorer compare panes.

These are NOT catalog morph sketches: they describe the TileLang factory that
opsim CA actually measured (`scripts/variants/expand_paths.py`).
"""

from __future__ import annotations

FACTORY_SYNOPSIS: dict[str, str] = {
    "per_token__compact_st_brc_e2b_ld__G8": """\
// CA factory: expand_paths._quant_ub_brc (G=8) — FULL kernel, not morph sketch
// VF0 (reduce+recip → compact materialize):
//   vload x → abs → vcmax{group=8} → vmax/eps → vdiv → vcvt → recip
//   vstore recip → recip_ub {group=8}          // Compact + MaterializeBoundary
// VF1 (expand apply → pack):
//   vload x
//   vload recip_ub {dist_mode=brc, group=8}    // Expand(brc) — ISA may emit E2B/BRC
//   vmul → cvt fp8 → vstore q_ub
// Host: copy x / q tiles. CA metrics attach to THIS factory, not the 4-line sketch.
""",
    "per_token__keeplive_vbrc__G8": """\
// CA factory: expand_paths._quant_vbrc (G=8) — single VF KeepLive expand
//   vload x → abs → vcmax{group=8} → recip (compact)
//   vbrc/vdup expand recip in-register → vmul → cvt → vstore
// No UB materialize between compact and expand.
""",
    "per_token__keeplive_vselr__G8": """\
// CA factory: expand_paths._quant_vselr (G=8)
//   compact recip kept live → Expand via vselr index path → apply → pack
""",
    "per_token__split_vf__G8": """\
// CA factory: same body as compact_st_brc_e2b_ld with explicit StageSplit
//   VF0: reduce+recip → group store compact
//   VF1: brc/e2b expand load → apply → pack
""",
    "cast_back__compact_st_brc_e2b_ld__G8": """\
// CA factory: cast_back + compact_st_brc_e2b_ld (G=8)
//   load compact scales → Expand(e2b/brc) → apply cast_back mul
""",
    "cast_back__keeplive_vbrc__G8": """\
// CA factory: cast_back + keeplive_vbrc (G=8)
""",
    "cast_back__keeplive_vselr__G8": """\
// CA factory: cast_back + keeplive_vselr (G=8)
""",
    "per_block__compact_st_brc_e2b_ld__G8": """\
// CA factory: per_block + compact_st_brc_e2b_ld (G=8)
""",
    "per_block__keeplive_vbrc__G8": """\
// CA factory: per_block + keeplive_vbrc (G=8)
""",
}


def factory_synopsis(cell: str | None) -> str | None:
    if not cell:
        return None
    return FACTORY_SYNOPSIS.get(
        cell,
        f"// CA factory cell: {cell}\n"
        "// See scripts/variants/expand_paths.py — full TileLang kernel, not catalog sketch.",
    )
