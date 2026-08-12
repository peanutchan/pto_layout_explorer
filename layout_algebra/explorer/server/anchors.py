"""Correlate layout-algebra morphs to concrete unified VMI IR sites.

Algebra is a *semantic* dataflow obligation language (not PTOAS pass order):

  Obligation  Compact / Pack     — must exist in the VMI; apply does not invent them
  Transform   Expand / MaterializeBoundary / KeepLive / StageSplit / Split
              — apply rewrites or annotates matching ops (residency + expand)
"""

from __future__ import annotations

import re
from typing import Any


# Morph role in the algebra language (not compiler pass order).
MORPH_KIND: dict[str, str] = {
    "Compact": "obligation",
    "Pack": "obligation",
    "Unpack": "obligation",
    "Deintlv": "obligation",
    "Intlv": "obligation",
    "Expand": "transform",
    "MaterializeBoundary": "transform",
    "KeepLive": "transform",  # residency rewrite (MHC / expand annotate)
    "StageSplit": "transform",  # vecscope cut rewrite
    "Split": "transform",  # axis/factor residency rewrite
    "HostTile": "policy",
}


def morph_kind(morph: str) -> str:
    root = morph.split("(", 1)[0].split("@", 1)[0].strip()
    return MORPH_KIND.get(root, "other")


def preferred_expand_mode(morphs: list[str]) -> str | None:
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
        if "masked_recompute" in low:
            return "masked_recompute"
        if "proposed" in low or "vgroup_bcast" in low:
            return "proposed"
        if "brc" in low:
            return "brc"
    return None


def expand_mode_matrix(G: int, facts: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """What Expand modes are valid *today* for this G + VMI facts."""
    facts = facts or {}
    has_store = bool(facts.get("has_group_store"))
    has_vbrc = bool(facts.get("has_group_vbrc"))
    rows = [
        {
            "mode": "vselr",
            "valid": has_vbrc,
            "apply": "annotate grouped pto.vmi.vbrc with preferred_expand=vselr",
            "note": "packed slots=8 carrier → VPTO vselr",
        },
        {
            "mode": "vbrc",
            "valid": has_vbrc,
            "apply": "annotate grouped vbrc; assignment prefers slots=1 → VPTO vdup",
            "note": "KeepLive-friendly register expand",
        },
        {
            "mode": "e2b",
            "valid": has_store and has_vbrc,
            "apply": "requires MaterializeBoundary; rewrite store+vbrc → vload{dist_mode=brc,E2B}",
            "note": "memory-boundary expand",
        },
        {
            "mode": "brc",
            "valid": G == 1 and has_store and has_vbrc,
            "apply": "MaterializeBoundary + Expand(1,brc) → BRC_B*",
            "note": "G>1 BRC_BLK not lowered in current PTOAS",
        },
        {
            "mode": "masked_recompute",
            "valid": False,
            "apply": "none",
            "note": "missing_lowering",
        },
    ]
    return rows


def _line_matches(line: str, *needles: str) -> bool:
    low = line.lower()
    return all(n.lower() in low for n in needles)


def _scan_sites(vmi: str) -> dict[str, list[dict[str, Any]]]:
    """Find concrete VMI sites that algebra morphs can bind to."""
    sites: dict[str, list[dict[str, Any]]] = {
        "compact_reduce": [],
        "compact_store": [],
        "expand_vbrc": [],
        "pack_store": [],
        "scalar_vbrc": [],
    }
    lines = vmi.splitlines()
    for i, raw in enumerate(lines, start=1):
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        ssa = ""
        m = re.match(r"(%[\w.]+)\s*=", line)
        if m:
            ssa = m.group(1)

        if re.search(r"pto\.vmi\.(vcmax|vcmin|vcadd|group_reduce)", line) and re.search(
            r"\{[^}]*group\s*=", line
        ):
            sites["compact_reduce"].append(
                {"line": i, "ssa": ssa, "op": line.split("{", 1)[0].strip()[:80], "text": line[:120]}
            )
        if re.search(r"pto\.vmi\.(vstore|group_store)\b", line) and re.search(
            r"\{[^}]*group\s*=", line
        ):
            sites["compact_store"].append(
                {"line": i, "ssa": ssa, "op": line.split("{", 1)[0].strip()[:80], "text": line[:120]}
            )
        if re.search(r"pto\.vmi\.vbrc\b", line) and re.search(r"\{[^}]*group\s*=", line):
            sites["expand_vbrc"].append(
                {"line": i, "ssa": ssa, "op": "pto.vmi.vbrc", "text": line[:120]}
            )
        elif re.search(r"pto\.vmi\.vbrc\b", line):
            sites["scalar_vbrc"].append(
                {"line": i, "ssa": ssa, "op": "pto.vmi.vbrc", "text": line[:120]}
            )
        if re.search(r"pto\.vmi\.vstore\b", line) and (
            "ui8" in line or "i8" in line or "xsi8" in line
        ):
            sites["pack_store"].append(
                {"line": i, "ssa": ssa, "op": "pto.vmi.vstore", "text": line[:120]}
            )
        # Also catch pack when store type is on next lines of a multi-line op.
        if _line_matches(line, "pto.vmi.vstore") and i + 1 <= len(lines):
            window = " ".join(lines[i - 1 : min(i + 2, len(lines))])
            if re.search(r"vreg<\d+xu?i8", window) and not any(
                s["line"] == i for s in sites["pack_store"]
            ):
                sites["pack_store"].append(
                    {
                        "line": i,
                        "ssa": ssa,
                        "op": "pto.vmi.vstore",
                        "text": line[:120],
                    }
                )
    return sites


def _bind(morph: str, sites: dict[str, list[dict[str, Any]]], mode: str | None) -> dict[str, Any]:
    kind = morph_kind(morph)
    low = morph.lower()
    root = morph.split("(", 1)[0]

    def hit(bucket: str, action: str, how: str) -> dict[str, Any]:
        found = sites.get(bucket) or []
        primary = found[0] if found else None
        return {
            "morph": morph,
            "kind": kind,
            "root": root,
            "action": action,
            "how_apply": how,
            "bound": primary is not None,
            "site": primary,
            "all_sites": found,
        }

    if root == "Compact":
        # Prefer reduce; store is the compact *carrier* side-channel.
        if sites["compact_reduce"]:
            return hit(
                "compact_reduce",
                "obligation: group-reduce produces compact(G)",
                "validate only — apply does not invent Compact",
            )
        return hit(
            "compact_store",
            "obligation: grouped store of compact(G)",
            "validate only — apply does not invent Compact",
        )
    if root == "Expand":
        return hit(
            "expand_vbrc",
            f"transform: grouped vbrc ← Expand(*,{mode or '?'})",
            {
                "vselr": "set preferred_expand=vselr on grouped vbrc",
                "vbrc": "set preferred_expand=vbrc on grouped vbrc (slots=1 / vdup)",
                "e2b": "with MaterializeBoundary: rewrite matching store+vbrc → vload E2B",
                "brc": "with MaterializeBoundary: rewrite matching store+vbrc → vload BRC",
            }.get(mode or "", "annotate or rewrite grouped vbrc"),
        )
    if root == "MaterializeBoundary":
        store = sites["compact_store"][0] if sites["compact_store"] else None
        exp = sites["expand_vbrc"][0] if sites["expand_vbrc"] else None
        return {
            "morph": morph,
            "kind": kind,
            "root": root,
            "action": "transform: ST→LD view split of compact carrier",
            "how_apply": "pair grouped vstore with consuming grouped vbrc; rewrite to vload",
            "bound": store is not None and exp is not None,
            "site": store,
            "expand_site": exp,
            "all_sites": sites["compact_store"],
        }
    if root == "KeepLive":
        return {
            "morph": morph,
            "kind": kind,
            "root": root,
            "action": "transform: keep carrier live (no UB reload / hoist spill)",
            "how_apply": (
                "Q-VMI: annotate preferred_expand on grouped vbrc; "
                "MHC: hoist mix-acc ST/LD out of chunk loop into iter_arg"
            ),
            "bound": bool(sites["expand_vbrc"]) or True,
            "site": sites["expand_vbrc"][0] if sites["expand_vbrc"] else None,
            "all_sites": sites["expand_vbrc"],
        }
    if root == "Pack":
        return hit(
            "pack_store",
            "obligation: narrow store packing (e.g. ui8 / PK4)",
            "validate / assignment — not rewritten by layout_plan apply",
        )
    if root == "StageSplit":
        return {
            "morph": morph,
            "kind": kind,
            "root": root,
            "action": "transform: cut vecscope at compact-store→expand",
            "how_apply": "split pto.vecscope into VF0/VF1 + mem_bar; expand reload in VF1",
            "bound": bool(sites["compact_store"]) and bool(sites["expand_vbrc"]),
            "site": sites["compact_store"][0] if sites["compact_store"] else None,
            "all_sites": sites["compact_store"],
        }
    if root == "Split":
        return {
            "morph": morph,
            "kind": kind,
            "root": root,
            "action": "transform: factor axis into outer×inner(B); materialize@outer",
            "how_apply": "KeepLive hoist then split scf.for; mem_bar once per outer tile",
            "bound": True,
            "site": None,
            "all_sites": [],
        }
    return {
        "morph": morph,
        "kind": kind,
        "root": root,
        "action": "see morph docs",
        "how_apply": "may be inferred from VPTO only",
        "bound": False,
        "site": None,
        "all_sites": [],
    }


def correlate_algebra_to_vmi(
    vmi_source: str,
    morphs: list[str],
    *,
    G: int = 8,
    facts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return morph→VMI anchors + Expand mode matrix for the explorer UI."""
    sites = _scan_sites(vmi_source or "")
    mode = preferred_expand_mode(morphs)
    anchors = [_bind(m, sites, mode) for m in morphs if m.strip()]
    legend = {
        "obligation": "Must already exist in VMI. Algebra names it; apply does not invent it.",
        "transform": "Apply pass rewrites or annotates matching ops (this is where Expand lands).",
        "policy": "Scheduling / liveness intent. Usually a no-op in apply; not pass order.",
    }
    return {
        "input_kind": "generated_unified_vmi_ir",
        "input_note": (
            "This unified pto.vmi MLIR is generated from the editable PTO DSL "
            "source; it is not the user-authored root and not VPTO."
        ),
        "algebra_note": (
            "Morph sequence is semantic dataflow (Compact carrier → Expand → …), "
            "not PTOAS pass order (infer → apply → assign → lower)."
        ),
        "preferred_expand": mode,
        "legend": legend,
        "sites": sites,
        "anchors": anchors,
        "expand_modes": expand_mode_matrix(G, facts),
        "pass_strip": [
            "PTO DSL (editable)",
            "unified pto.vmi (generated)",
            "layout.algebra (VMI-bound)",
            "pto.vmi.layout_plan (override file)",
            "vmi-apply-layout-plan (annotate/rewrite Expand)",
            "vmi-layout-assignment",
            "vmi-to-vpto",
        ],
    }


def attach_dsl_provenance(
    correlation: dict[str, Any],
    dsl_provenance: dict[str, Any] | None,
) -> dict[str, Any]:
    """Attach the DSL source line that generated each anchored VMI operation."""
    if not dsl_provenance:
        return correlation
    mappings = dsl_provenance.get("mappings") or []
    by_vmi_line = {
        int(mapping["vmi_line"]): mapping
        for mapping in mappings
        if mapping.get("vmi_line") is not None
    }
    for anchor in correlation.get("anchors") or []:
        site = anchor.get("site") or anchor.get("expand_site")
        if not site:
            continue
        mapping = by_vmi_line.get(int(site.get("line") or -1))
        if mapping:
            anchor["dsl_site"] = {
                "line": mapping.get("dsl_line"),
                "col": mapping.get("dsl_col"),
                "text": mapping.get("dsl_text"),
                "marker": mapping.get("site"),
            }
    correlation["dsl_provenance"] = dsl_provenance
    return correlation


def attach_vpto_evidence(
    correlation: dict[str, Any],
    vpto: str,
) -> dict[str, Any]:
    """Attach concrete VPTO line evidence for each algebra morph."""
    lines = vpto.splitlines()
    mode = correlation.get("preferred_expand")
    for anchor in correlation.get("anchors") or []:
        root = anchor.get("root")
        patterns: list[str] = []
        if root == "Expand":
            patterns = {
                "vbrc": ["pto.vdup", "pto.vsel "],
                "vselr": ["pto.vselr"],
                "e2b": ['dist = "E2B_', "E2B_"],
                "brc": ['dist = "BRC_', "BRC_"],
            }.get(mode, [])
        elif root == "Compact":
            patterns = ["pto.vcg", "pto.vcmax", "pto.vcmin", "pto.vcadd", "pto.vsqz"]
        elif root == "Pack":
            patterns = ["pto.vcvt", "pto.vpack", 'part = "P']
        evidence: list[dict[str, Any]] = []
        for line_no, line in enumerate(lines, start=1):
            if any(pattern in line for pattern in patterns):
                evidence.append({"line": line_no, "text": line.strip()})
                if len(evidence) == 4:
                    break
        anchor["vpto_evidence"] = evidence
    return correlation


# ---------------------------------------------------------------------------
# Assigned VMI → VPTO 1:n trace (heuristic; not MLIR debug-loc provenance)
# ---------------------------------------------------------------------------

# Each rule: (kind, assigned_regex, match_fn(vpto_line)->bool, max_hits)
# Prefer specific expand / group sites; generic arith is omitted (1:1 noise).


def _vpto_has(*needles: str):
    def _fn(text: str) -> bool:
        return any(n in text for n in needles)

    return _fn


def _vpto_vbrc_expand(text: str) -> bool:
    """Group-broadcast vbrc expands to register-source vdups with position."""
    return "pto.vdup" in text and "position" in text


def _vpto_pack_part(text: str) -> bool:
    return 'part = "P' in text or "pto.vpack" in text


def _vpto_group_store(text: str) -> bool:
    return "pto.vsts" in text and ("1PT_" in text or "dist =" in text)


_ASSIGNED_TO_VPTO: list[tuple[str, re.Pattern[str], Any, int]] = [
    (
        "group_broadcast→vbrc/vdup",
        re.compile(
            r"pto\.vmi\.group_broadcast\b.*preferred_expand\s*=\s*\"vbrc\"", re.I
        ),
        _vpto_vbrc_expand,
        8,
    ),
    (
        "group_broadcast→vselr",
        re.compile(
            r"pto\.vmi\.group_broadcast\b.*preferred_expand\s*=\s*\"vselr\"", re.I
        ),
        _vpto_has("pto.vselr"),
        8,
    ),
    (
        "group_broadcast→expand",
        re.compile(r"pto\.vmi\.group_broadcast\b", re.I),
        lambda t: _vpto_vbrc_expand(t)
        or "pto.vselr" in t
        or 'dist = "E2B_' in t
        or 'dist = "BRC_' in t,
        8,
    ),
    (
        "group_store→vsts",
        re.compile(r"pto\.vmi\.group_store\b", re.I),
        _vpto_group_store,
        16,
    ),
    (
        "group_reduce→vcg*",
        re.compile(r"pto\.vmi\.group_reduce_", re.I),
        _vpto_has("pto.vcgmax", "pto.vcgmin", "pto.vcgadd", "pto.vcg", "pto.vsqz"),
        8,
    ),
    (
        "load→deintlv/vldsx",
        re.compile(r"pto\.vmi\.load\b.*deinterleaved", re.I),
        _vpto_has("pto.vldsx", "DINTLV", "pto.vlds"),
        8,
    ),
    (
        "load→e2b/brc",
        re.compile(
            r"pto\.vmi\.load\b.*(?:preferred_expand\s*=\s*\"e2b\"|dist_mode\s*=\s*\"(?:brc|e2b)\")",
            re.I,
        ),
        _vpto_has('dist = "E2B_', "E2B_", 'dist = "BRC_', "BRC_", "pto.vlds"),
        8,
    ),
    (
        "load→vlds",
        re.compile(r"pto\.vmi\.load\b", re.I),
        _vpto_has("pto.vlds", "pto.vldsx", "pto.vld "),
        6,
    ),
    (
        "store ui8→pack",
        re.compile(r"pto\.vmi\.store\b.*xui8", re.I),
        lambda t: _vpto_pack_part(t) or ("pto.vsts" in t and "ui8" in t),
        12,
    ),
    (
        "trunci→pack",
        re.compile(r"pto\.vmi\.trunci\b.*xui8", re.I),
        _vpto_pack_part,
        8,
    ),
    (
        "extf→vcvt",
        re.compile(r"pto\.vmi\.extf\b", re.I),
        lambda t: "pto.vcvt" in t and 'part = "' in t and 'part = "P' not in t,
        8,
    ),
    (
        "store→vsts",
        re.compile(r"pto\.vmi\.store\b", re.I),
        _vpto_has("pto.vsts"),
        4,
    ),
    (
        "broadcast→vdup",
        re.compile(r"pto\.vmi\.broadcast\b", re.I),
        lambda t: "pto.vdup" in t and "position" not in t,
        1,
    ),
    (
        "mem_bar",
        re.compile(r"pto\.mem_bar\b", re.I),
        _vpto_has("pto.mem_bar"),
        2,
    ),
    (
        "vecscope",
        re.compile(r"pto\.vecscope\b", re.I),
        _vpto_has("pto.vecscope"),
        2,
    ),
]


# Claim priority: expand / group / pack first so scalar broadcast cannot steal.
_KIND_PRIORITY: dict[str, int] = {
    "group_broadcast→vbrc/vdup": 100,
    "group_broadcast→vselr": 100,
    "group_broadcast→expand": 95,
    "group_store→vsts": 90,
    "group_reduce→vcg*": 88,
    "load→e2b/brc": 85,
    "trunci→pack": 80,
    "store ui8→pack": 78,
    "load→deintlv/vldsx": 70,
    "extf→vcvt": 65,
    "mem_bar": 60,
    "vecscope": 55,
    "store→vsts": 40,
    "load→vlds": 35,
    "broadcast→vdup": 20,
}


def correlate_assigned_to_vpto(
    assigned_vmi: str,
    vpto: str,
) -> dict[str, Any]:
    """Build a heuristic 1:n map from assigned-VMI lines to VPTO lines.

    This is *not* compiler debug-loc provenance. High-value expand sites
    (group_broadcast, group_store, pack, …) claim VPTO lines first so scalar
    broadcasts cannot steal the expansion slice.
    """
    a_lines = (assigned_vmi or "").splitlines()
    v_lines = (vpto or "").splitlines()
    used_vpto: set[int] = set()
    reverse: dict[int, list[str]] = {}

    sites: list[dict[str, Any]] = []
    for a_ln, raw in enumerate(a_lines, start=1):
        line = raw.strip()
        if not line or line.startswith("//") or line.startswith("#"):
            continue
        kind = None
        pred = None
        limit = 4
        for k, pat, fn, lim in _ASSIGNED_TO_VPTO:
            if pat.search(line):
                kind, pred, limit = k, fn, lim
                break
        if not kind:
            continue
        sites.append(
            {
                "id": f"a{a_ln}",
                "kind": kind,
                "assigned_line": a_ln,
                "assigned_text": line[:160],
                "pred": pred,
                "limit": limit,
                "priority": _KIND_PRIORITY.get(kind, 10),
            }
        )

    # Claim in priority order; ties keep assigned document order.
    claim_order = sorted(
        sites, key=lambda s: (-s["priority"], s["assigned_line"])
    )

    def _take_hits(pred, limit: int) -> list[dict[str, Any]]:
        hits: list[dict[str, Any]] = []
        for ln, text in enumerate(v_lines, start=1):
            if ln in used_vpto:
                continue
            if pred(text):
                used_vpto.add(ln)
                hits.append({"line": ln, "text": text.strip()[:200]})
                if len(hits) >= limit:
                    break
        return hits

    hits_by_id: dict[str, list[dict[str, Any]]] = {}
    for site in claim_order:
        hits = _take_hits(site["pred"], site["limit"])
        hits_by_id[site["id"]] = hits
        for h in hits:
            reverse.setdefault(h["line"], []).append(site["id"])

    # Emit links in assigned-line order for the UI table.
    links: list[dict[str, Any]] = []
    for site in sites:
        hits = hits_by_id.get(site["id"]) or []
        links.append(
            {
                "id": site["id"],
                "kind": site["kind"],
                "assigned_line": site["assigned_line"],
                "assigned_text": site["assigned_text"],
                "vpto_lines": hits,
                "n": len(hits),
                "confidence": "heuristic",
            }
        )

    n_linked = sum(1 for x in links if x["n"])
    n_expand = sum(x["n"] for x in links)
    return {
        "links": links,
        "reverse": {str(k): v for k, v in reverse.items()},
        "summary": {
            "assigned_lines": len(a_lines),
            "vpto_lines": len(v_lines),
            "n_sites": len(links),
            "n_linked_sites": n_linked,
            "n_vpto_hits": n_expand,
            "note": (
                "1:n heuristic by opcode family; expand/group/pack claim first. "
                "Not MLIR FileLineCol provenance."
            ),
        },
    }