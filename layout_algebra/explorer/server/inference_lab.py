"""PTOAS expand-site inference lab (Legal tree + rooftop + residual).

This is a *rule / IR design* view, not a viewer of a lowering PTOAS already
picked and not an enumeration of every auto-infer schedule.

Three layers (never smash into one Compact→Expand→KeepLive string):

  (A) Discrete Legal tree  — V1/V2: why a mapping is even allowed
  (B) Theory rooftop cost  — analytical terms from TargetCaps / cost_model
  (C) θ residual           — heuristic / CA gap; calibration, not a new ISA rule

KeepLive is the *absence* of a Materialize rewrite, not a token agents author.
Layout algebra (Layout : Coord → Index) stays the V1 verifier elsewhere.

First slice is designed around Q-VMI-01 (grouped expand after vcmax→vcgmax).
Numbers attached to leaves are labeled STUB until Exact CA is wired here.
"""

from __future__ import annotations

import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

_SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from cost_model import load_caps, score_group_expand  # type: ignore  # noqa: E402

from .anchors import _scan_sites
from .enumerate import VMIFacts, analyze_vmi

EXPLORER_ROOT = Path(__file__).resolve().parents[1]
LAYOUT_ROOT = EXPLORER_ROOT.parent
CAPS_PATH = LAYOUT_ROOT / "target_caps_a5.calibrated.yaml"
MANIFESTS = EXPLORER_ROOT / "manifests"

LeafId = Literal["vselr", "vdup", "e2b", "splat_vdup"]
SourceKind = Literal["compact_group", "scalar_splat", "unknown"]
Residency = Literal["keeplive", "materialize"]


def _never(value: object) -> None:
    """Exhaustive-switch helper: new leaf/source variants fail here."""
    raise AssertionError(f"unhandled inference-lab variant: {value!r}")


@dataclass
class SitePin:
    line: int | None
    ssa: str
    op: str
    text: str
    role: str


@dataclass
class RooftopTerm:
    name: str
    value: float
    unit: str
    note: str
    stub: bool = True


@dataclass
class Leaf:
    id: LeafId
    label: str
    legal: bool
    why: str
    isa_hint: str
    site: SitePin | None
    rooftop_terms: list[RooftopTerm] = field(default_factory=list)
    rooftop_total: float | None = None
    rooftop_stub: bool = True
    ptoas_pick: bool = False


@dataclass
class TreeNode:
    id: str
    question: str
    answer: str
    taken: bool
    why: str
    children: list["TreeNode"] = field(default_factory=list)
    leaf_ids: list[str] = field(default_factory=list)


def _parse_simple_plan(text: str) -> dict[str, Any]:
    """Tiny key: value reader for explorer .plan files (no PyYAML required)."""
    out: dict[str, Any] = {}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()
        low = val.lower()
        if low in ("true", "false"):
            out[key] = low == "true"
        elif re.fullmatch(r"-?\d+", val):
            out[key] = int(val)
        else:
            out[key] = val
    return out


def load_fixture_pick(pattern_id: str) -> dict[str, Any] | None:
    """PTOAS / override pick for a designed fixture. Not an auto-infer champion."""
    if pattern_id != "Q-VMI-01":
        return None
    path = MANIFESTS / "Q-VMI-01_override_vselr.plan"
    if not path.exists():
        return None
    plan = _parse_simple_plan(path.read_text())
    pref = str(plan.get("preferred_expand") or "").lower()
    materialize = bool(plan.get("materialize_boundary"))
    return {
        "source": "override_plan",
        "path": str(path.relative_to(EXPLORER_ROOT)),
        "preferred_expand": pref or None,
        "materialize_boundary": materialize,
        "residency": "materialize" if materialize else "keeplive",
        "group": plan.get("group"),
        "note": (
            "Q-VMI-01 designed pick is preferred_expand=vselr with "
            "materialize_boundary=false (KeepLive = no rewrite)."
        ),
    }


def _window(lines: list[str], start: int, n: int = 3) -> str:
    return " ".join(lines[start : start + n])


def _find_uses(vmi: str, ssa: str) -> list[SitePin]:
    if not ssa:
        return []
    uses: list[SitePin] = []
    token = re.compile(rf"(?<![\w%]){re.escape(ssa)}(?![\w.])")
    for i, raw in enumerate(vmi.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        if line.startswith(f"{ssa} " ) or line.startswith(f"{ssa}="):
            continue
        if not token.search(line):
            continue
        op = "unknown"
        mop = re.search(r"pto\.vmi\.(\w+)", line)
        if mop:
            op = f"pto.vmi.{mop.group(1)}"
        uses.append(
            SitePin(line=i, ssa=ssa, op=op, text=line[:140], role="consumer")
        )
    return uses


def _detect_expand_site(vmi: str, facts: VMIFacts) -> dict[str, Any]:
    sites = _scan_sites(vmi)
    lines = vmi.splitlines()
    expand = (sites.get("expand_vbrc") or [None])[0]
    compact = (sites.get("compact_reduce") or [None])[0]
    store = (sites.get("compact_store") or [None])[0]
    scalar = sites.get("scalar_vbrc") or []

    compact_vl = None
    expanded_vl = None
    dtype = facts.dtype_hint
    if expand:
        idx = max(0, int(expand["line"]) - 1)
        blob = _window(lines, idx, 3)
        shapes = list(re.finditer(r"vreg<(\d+)x([A-Za-z0-9_]+)>", blob)
        )
        if len(shapes) >= 2:
            compact_vl = int(shapes[0].group(1))
            expanded_vl = int(shapes[1].group(1))
            dtype = shapes[1].group(2)
        elif len(shapes) == 1:
            expanded_vl = int(shapes[0].group(1))
            dtype = shapes[0].group(2)
    if compact and compact_vl is None:
        blob = _window(lines, max(0, int(compact["line"]) - 1), 4)
        shapes = list(re.finditer(r"vreg<(\d+)x([A-Za-z0-9_]+)>", blob))
        if shapes:
            compact_vl = int(shapes[-1].group(1))

    expand_ssa = (expand or {}).get("ssa") or ""
    consumers = _find_uses(vmi, expand_ssa) if expand_ssa else []
    consumer_ops = [c.op for c in consumers]
    consumer_is_vcgmax = any(
        op.endswith("vcgmax") or op.endswith("vcmax") for op in consumer_ops
    )
    producer_is_grouped_reduce = bool(compact) or facts.has_group_reduce

    source_kind: SourceKind
    if facts.has_group_vbrc or facts.has_group_reduce:
        source_kind = "compact_group"
    elif scalar and not facts.has_group_vbrc:
        source_kind = "scalar_splat"
    else:
        source_kind = "unknown"

    expand_needed = bool(
        facts.needs_expand
        or (compact_vl and expanded_vl and expanded_vl > compact_vl)
    )

    return {
        "sites": sites,
        "expand": expand,
        "compact": compact,
        "store": store,
        "scalar_vbrc": scalar,
        "expand_ssa": expand_ssa,
        "consumers": consumers,
        "consumer_ops": consumer_ops,
        "consumer_is_vcgmax": consumer_is_vcgmax,
        "producer_is_grouped_reduce": producer_is_grouped_reduce,
        "source_kind": source_kind,
        "expand_needed": expand_needed,
        "compact_vl": compact_vl,
        "expanded_vl": expanded_vl,
        "dtype": dtype,
        "G": facts.primary_G,
    }


def _site_pin(raw: dict[str, Any] | None, role: str) -> SitePin | None:
    if not raw:
        return None
    return SitePin(
        line=raw.get("line"),
        ssa=raw.get("ssa") or "",
        op=raw.get("op") or "",
        text=raw.get("text") or "",
        role=role,
    )


def _rooftop_for_leaf(
    leaf_id: LeafId,
    *,
    caps: dict[str, Any],
    K: int,
    compact_vl: int,
    expanded_vl: int,
    fatness_tiles: float,
) -> tuple[list[RooftopTerm], float]:
    """Analytical rooftop terms. STUB: not Exact CA, not a fitted θ residual."""
    w = caps["layout_score_weights"]
    exu = caps["exu_shuffle_cost"]
    terms: list[RooftopTerm] = []
    total = 0.0

    if leaf_id == "vselr":
        permute = float(K) * float(exu["vselr"]["lat"])
        slide = float(w["w_slide"]) * (float(K) * float(exu["vselr"]["slide_weight"]))
        live = float(w["w_live"]) * fatness_tiles
        terms = [
            RooftopTerm(
                "permute_lat",
                permute,
                "cyc",
                f"K={K} × vselr_permute={exu['vselr']['lat']} (STUB from target_caps)",
            ),
            RooftopTerm(
                "slide_score",
                slide,
                "soft",
                "w_slide × K × vselr.slide_weight — permute tax (STUB)",
            ),
            RooftopTerm(
                "live_fatness",
                live,
                "soft",
                (
                    f"w_live × live_tiles={fatness_tiles:.2f} "
                    f"(expanded {expanded_vl} / compact {compact_vl}). "
                    "vselr grows with live vector fatness (STUB)"
                ),
            ),
        ]
        total = slide + live
    elif leaf_id == "vdup":
        bcast = float(K) * float(exu["vbrc"]["lat"])
        slide = float(w["w_slide"]) * float(K)
        width_bonus = 0.0
        if expanded_vl >= 128:
            width_bonus = -0.25 * slide
        terms = [
            RooftopTerm(
                "bcast_lat",
                bcast,
                "cyc",
                f"K={K} × vbrc/vdup lat={exu['vbrc']['lat']} (STUB)",
            ),
            RooftopTerm(
                "slide_score",
                slide,
                "soft",
                "w_slide × K — grouped broadcast, not a permute (STUB)",
            ),
            RooftopTerm(
                "wide_expand_adjust",
                width_bonus,
                "soft",
                (
                    f"vdup can win when expanded width is large "
                    f"(VL={expanded_vl} vs compact {compact_vl}) (STUB)"
                ),
            ),
        ]
        total = slide + width_bonus
    elif leaf_id == "e2b":
        ldst = float(w["w_ldst"]) * float(K)
        membar = float(w.get("w_membar", 20.0))
        terms = [
            RooftopTerm(
                "ldst",
                ldst,
                "soft",
                f"w_ldst × K + membar — Materialize/E2B branch only (STUB)",
            ),
            RooftopTerm(
                "membar",
                membar,
                "soft",
                "w_membar × N_boundary=1 (STUB)",
            ),
        ]
        total = ldst + membar
    elif leaf_id == "splat_vdup":
        terms = [
            RooftopTerm(
                "n/a",
                0.0,
                "none",
                "scalar splat path is not on this expand site (STUB)",
            )
        ]
        total = 0.0
    else:
        _never(leaf_id)
    return terms, total


def _build_leaves(
    *,
    ctx: dict[str, Any],
    residency: Residency,
    pick_expand: str | None,
    caps: dict[str, Any],
    K: int,
) -> list[Leaf]:
    expand_pin = _site_pin(ctx["expand"], "expand_site")
    compact_vl = int(ctx["compact_vl"] or ctx["G"] or 8)
    expanded_vl = int(ctx["expanded_vl"] or 256)
    # Physical live tiles: f32 VL=64 on A5 seed caps.
    vl_phys = 64
    fatness_tiles = max(1.0, expanded_vl / vl_phys)

    source_kind: SourceKind = ctx["source_kind"]
    keep = residency == "keeplive"

    def rooftop(leaf_id: LeafId) -> tuple[list[RooftopTerm], float]:
        return _rooftop_for_leaf(
            leaf_id,
            caps=caps,
            K=K,
            compact_vl=compact_vl,
            expanded_vl=expanded_vl,
            fatness_tiles=fatness_tiles,
        )

    leaves: list[Leaf] = []

    # --- Legal expand-mode peers on the KeepLive site ---
    vselr_terms, vselr_tot = rooftop("vselr")
    vselr_legal = source_kind == "compact_group" and bool(ctx["expand"])
    leaves.append(
        Leaf(
            id="vselr",
            label="vselr (packed-group permute)",
            legal=vselr_legal,
            why=(
                "Compact group carrier can be redistributed by vselr. "
                "Legal because source is grouped compact, not a scalar splat."
                if vselr_legal
                else "No grouped expand site to pin vselr to."
            ),
            isa_hint="vselr",
            site=expand_pin,
            rooftop_terms=vselr_terms,
            rooftop_total=vselr_tot,
            ptoas_pick=pick_expand == "vselr",
        )
    )

    vdup_terms, vdup_tot = rooftop("vdup")
    vdup_legal = source_kind == "compact_group" and bool(ctx["expand"])
    leaves.append(
        Leaf(
            id="vdup",
            label="vdup / vbrc (grouped broadcast)",
            legal=vdup_legal,
            why=(
                "Grouped broadcast of the compact carrier (VPTO vdup). "
                "Legal peer of vselr on this site. Rooftop — not a new lemma — "
                "says vdup can win when expanded width is large."
                if vdup_legal
                else "No grouped expand site."
            ),
            isa_hint="vdup",
            site=expand_pin,
            rooftop_terms=vdup_terms,
            rooftop_total=vdup_tot,
            ptoas_pick=pick_expand in ("vbrc", "vdup"),
        )
    )

    # --- Dead / other-rule leaves (one-line why, not a peer schedule list) ---
    e2b_terms, e2b_tot = rooftop("e2b")
    if keep:
        e2b_why = (
            "KeepLive already (no Materialize rewrite) ⇒ e2b/Materialize is "
            "another rule, not a peer of vselr on this leaf."
        )
        e2b_legal = False
    else:
        e2b_why = (
            "Materialize rewrite is in effect; E2B is the LSU expand on that "
            "other branch (not scored as a KeepLive peer)."
        )
        e2b_legal = bool(ctx["store"]) and bool(ctx["expand"])
    leaves.append(
        Leaf(
            id="e2b",
            label="e2b (Materialize / ST→LD)",
            legal=e2b_legal,
            why=e2b_why,
            isa_hint="vlds.E2B",
            site=_site_pin(ctx["store"], "materialize_store") or expand_pin,
            rooftop_terms=e2b_terms if e2b_legal else [],
            rooftop_total=e2b_tot if e2b_legal else None,
            ptoas_pick=pick_expand == "e2b",
        )
    )

    splat_terms, splat_tot = rooftop("splat_vdup")
    splat_legal = source_kind == "scalar_splat"
    leaves.append(
        Leaf(
            id="splat_vdup",
            label="scalar splat vdup (R1)",
            legal=splat_legal,
            why=(
                "Source is a compact group, not a splat ⇒ scalar vdup is noise "
                "on this site (that is the P-BRC-02 / R1 tree)."
                if not splat_legal
                else "Scalar/splat source: R1 vdup vs mem BRC (not this fixture)."
            ),
            isa_hint="vdup",
            site=None,
            rooftop_terms=splat_terms if splat_legal else [],
            rooftop_total=splat_tot if splat_legal else None,
        )
    )

    return leaves


def _build_tree(ctx: dict[str, Any], residency: Residency, leaves: list[Leaf]) -> TreeNode:
    source_kind: SourceKind = ctx["source_kind"]
    expand_needed = bool(ctx["expand_needed"])
    producer = bool(ctx["producer_is_grouped_reduce"])
    consumer_vcg = bool(ctx["consumer_is_vcgmax"])
    G = ctx["G"] or 8
    compact_vl = ctx["compact_vl"] or G
    expanded_vl = ctx["expanded_vl"] or "?"

    live_ids = [lf.id for lf in leaves if lf.legal]
    dead_e2b = next((lf for lf in leaves if lf.id == "e2b"), None)
    dead_splat = next((lf for lf in leaves if lf.id == "splat_vdup"), None)

    legal_node = TreeNode(
        id="legal_leaves",
        question="Legal expand modes on this KeepLive site?",
        answer=", ".join(live_ids) or "none",
        taken=True,
        why=(
            "Only expand-mode peers belong here. Do not list StageSplit / "
            "every auto-infer schedule. Cost (B) chooses among these leaves."
        ),
        leaf_ids=live_ids,
    )

    keep_node = TreeNode(
        id="residency",
        question="Materialize rewrite already required?",
        answer="no — KeepLive (absence of rewrite)"
        if residency == "keeplive"
        else "yes — Materialize branch",
        taken=residency == "keeplive",
        why=(
            "KeepLive is not a morph token. If no ST→LD rewrite is in the plan, "
            "e2b is a different rule, not a peer of vselr."
        ),
        children=[
            legal_node,
            TreeNode(
                id="e2b_other_rule",
                question="Materialize / e2b on this same leaf?",
                answer="dead",
                taken=False,
                why=dead_e2b.why if dead_e2b else "other rule",
                leaf_ids=["e2b"],
            ),
        ],
    )

    consumer_node = TreeNode(
        id="consumer",
        question="Is the expand consumer vcgmax?",
        answer="yes" if consumer_vcg else "no — apply (vdiv), not vcgmax",
        taken=True,
        why=(
            "Q-VMI-01 expand feeds the scale apply (vdiv), not another reduce. "
            "The compact *producer* is the vcgmax-family op. That is enough to "
            "open {vselr, vdup} — consumer-is-vcgmax is a later filter, not a "
            "new ISA atom."
        ),
        children=[keep_node],
    )

    producer_node = TreeNode(
        id="producer",
        question="Compact producer is grouped reduce (vcmax → vcgmax)?",
        answer="yes" if producer else "no",
        taken=producer,
        why=(
            "Grouped expand after vcgmax-family compact is the Q-VMI-01 site. "
            "Both vselr and vdup are Legal on that source."
            if producer
            else "No grouped reduce pin — not the Q-VMI-01 argument."
        ),
        children=[consumer_node] if producer else [],
    )

    splat_child = TreeNode(
        id="scalar_splat",
        question="Source is scalar/splat?",
        answer="no",
        taken=False,
        why=dead_splat.why if dead_splat else "not a splat",
        leaf_ids=["splat_vdup"],
    )

    if source_kind == "compact_group":
        source_node = TreeNode(
            id="source_kind",
            question="Source kind?",
            answer=f"compact group (G={G}, VL {compact_vl} → {expanded_vl})",
            taken=True,
            why="Grouped vbrc of a compact carrier, not a scalar splat.",
            children=[producer_node, splat_child],
        )
    elif source_kind == "scalar_splat":
        source_node = TreeNode(
            id="source_kind",
            question="Source kind?",
            answer="scalar/splat",
            taken=True,
            why="R1 tree (P-BRC-02), not this slice.",
            children=[splat_child],
        )
    elif source_kind == "unknown":
        source_node = TreeNode(
            id="source_kind",
            question="Source kind?",
            answer="unknown",
            taken=False,
            why="No compact-group or splat expand site detected.",
        )
    else:
        _never(source_kind)

    if expand_needed:
        root = TreeNode(
            id="expand_needed",
            question="Expand needed?",
            answer="yes",
            taken=True,
            why=(
                f"Compact G={G} result is consumed at a wider VL "
                f"({compact_vl} → {expanded_vl})."
            ),
            children=[source_node],
        )
    else:
        root = TreeNode(
            id="expand_needed",
            question="Expand needed?",
            answer="no",
            taken=True,
            why="No compact→wide use. Identity / no expand-site inference.",
        )
    return root


def _catalog_scores(caps: dict[str, Any], K: int) -> dict[str, Any]:
    ranked = score_group_expand(caps, K=K, extra_vf=0)
    return {
        p.name: {
            "score": p.score,
            "mi": p.mi,
            "detail": p.detail,
            "stub": True,
        }
        for p in ranked
    }


def build_inference_lab(
    vmi_source: str,
    *,
    pattern_id: str = "custom",
    G: int | None = None,
    dtype: str | None = None,
    caps_path: Path | None = None,
) -> dict[str, Any]:
    """Build the Q-VMI-01 expand-site lab. Other fixtures get a pointer, not a fake tree."""
    facts = analyze_vmi(vmi_source or "")
    g = G or facts.primary_G or 8
    dt = dtype or facts.dtype_hint or "f32"
    first_slice = pattern_id == "Q-VMI-01"

    if not first_slice:
        return {
            "ok": False,
            "supported": False,
            "pattern_id": pattern_id,
            "slice": "Q-VMI-01",
            "layers": _layers_doc(),
            "note": (
                "First slice is Q-VMI-01 only. Open that fixture for the "
                "expand-site Legal tree + rooftop. Do not treat other templates "
                "as designed rule-lab cases yet (next: P-BRC-02)."
            ),
        }

    ctx = _detect_expand_site(vmi_source or "", facts)
    pick = load_fixture_pick(pattern_id) or {
        "source": "missing_override",
        "preferred_expand": "vselr",
        "materialize_boundary": False,
        "residency": "keeplive",
        "note": "Override plan missing; defaulting to designed Q-VMI-01 pick vselr.",
    }
    residency: Residency = "materialize" if pick.get("materialize_boundary") else "keeplive"
    pick_expand = (pick.get("preferred_expand") or "").lower() or None

    resolved_caps = caps_path
    if resolved_caps is None:
        if CAPS_PATH.exists():
            resolved_caps = CAPS_PATH
        else:
            seed = LAYOUT_ROOT / "target_caps_a5.yaml"
            resolved_caps = seed if seed.exists() else None
    caps = load_caps(resolved_caps)
    K = 2 if int(g) >= 8 else 1

    leaves = _build_leaves(
        ctx=ctx,
        residency=residency,
        pick_expand=pick_expand,
        caps=caps,
        K=K,
    )
    tree = _build_tree(ctx, residency, leaves)
    catalog = _catalog_scores(caps, K)

    pick_leaf = next((lf for lf in leaves if lf.ptoas_pick), None)
    legal_live = [lf for lf in leaves if lf.legal]
    rooftop_best = None
    if legal_live:
        rooftop_best = min(
            legal_live,
            key=lambda lf: lf.rooftop_total if lf.rooftop_total is not None else 1e9,
        )

    residual = {
        "stub": True,
        "label": "θ residual (CA − rooftop)",
        "value": None,
        "unit": "cyc",
        "pick_leaf": pick_leaf.id if pick_leaf else None,
        "pick_rooftop": pick_leaf.rooftop_total if pick_leaf else None,
        "rooftop_best_leaf": rooftop_best.id if rooftop_best else None,
        "rooftop_best_total": rooftop_best.rooftop_total if rooftop_best else None,
        "exact_ca": None,
        "note": (
            "STUB: Exact CA is not wired on this inference-lab path. "
            "A later CA mismatch is a calibration / named PTOAS-branch bug, "
            "not a new V2 atom. Do not promote a CA win into isa_op_catalog.yaml."
        ),
    }

    argument = _argument(ctx, residency, pick_leaf, legal_live)

    return {
        "ok": True,
        "supported": True,
        "pattern_id": pattern_id,
        "slice": "Q-VMI-01",
        "layers": _layers_doc(),
        "argument": argument,
        "facts": {
            "groups": facts.groups,
            "primary_G": g,
            "dtype": dt,
            "has_group_reduce": facts.has_group_reduce,
            "has_group_store": facts.has_group_store,
            "has_group_vbrc": facts.has_group_vbrc,
            "needs_expand": facts.needs_expand,
            "source_kind": ctx["source_kind"],
            "expand_needed": ctx["expand_needed"],
            "producer_is_grouped_reduce": ctx["producer_is_grouped_reduce"],
            "consumer_is_vcgmax": ctx["consumer_is_vcgmax"],
            "consumer_ops": ctx["consumer_ops"],
            "compact_vl": ctx["compact_vl"],
            "expanded_vl": ctx["expanded_vl"],
            "residency": residency,
        },
        "site": {
            "expand": asdict(p) if (p := _site_pin(ctx["expand"], "expand_site")) else None,
            "compact_producer": asdict(p)
            if (p := _site_pin(ctx["compact"], "compact_reduce"))
            else None,
            "compact_store": asdict(p)
            if (p := _site_pin(ctx["store"], "compact_store"))
            else None,
            "consumers": [asdict(c) for c in ctx["consumers"]],
        },
        "tree": asdict(tree),
        "leaves": [_leaf_dict(lf) for lf in leaves],
        "pick": {
            **pick,
            "leaf_id": pick_leaf.id if pick_leaf else pick_expand,
            "label": pick_leaf.label if pick_leaf else pick_expand,
            "highlighted": True,
        },
        "residual": residual,
        "catalog_soft_scores": catalog,
        "cost_K": K,
        "stub_banner": (
            "Rooftop totals and residual are STUB analytical numbers from "
            "cost_model / target_caps. They are not Exact CA."
        ),
        "note": (
            "Legal tree only. Agents refine shape-effect inferences; they do "
            "not edit PTOAS C++ and do not author Compact→Expand→KeepLive strings."
        ),
    }


def _layers_doc() -> dict[str, str]:
    return {
        "A": "Legal decision tree (V1/V2) — discrete, small, formal",
        "B": "Theory rooftop cost — analytical / STUB from TargetCaps",
        "C": "θ residual — heuristic coefficients; CA mismatch is calibration",
    }


def _argument(
    ctx: dict[str, Any],
    residency: Residency,
    pick_leaf: Leaf | None,
    legal_live: list[Leaf],
) -> str:
    G = ctx["G"] or 8
    compact_vl = ctx["compact_vl"] or G
    expanded_vl = ctx["expanded_vl"] or "?"
    pick_name = pick_leaf.id if pick_leaf else "?"
    legal_names = ", ".join(lf.id for lf in legal_live) or "none"
    return (
        f"Expand is required because a compact G={G} carrier ({compact_vl}) is "
        f"used at VL={expanded_vl}. The source is a compact group from "
        f"vcmax→vcgmax, not a scalar splat, so the Legal expand modes are "
        f"{{{legal_names}}}. KeepLive is already the residency "
        f"({residency} = no Materialize rewrite), so e2b is another rule, not "
        f"a peer. PTOAS override pick on this fixture is {pick_name}. "
        f"vselr rooftop grows with live fatness; vdup can win when the "
        f"expanded width is large — that is layer B, not a new algebra lemma."
    )


def _leaf_dict(leaf: Leaf) -> dict[str, Any]:
    return {
        "id": leaf.id,
        "label": leaf.label,
        "legal": leaf.legal,
        "why": leaf.why,
        "isa_hint": leaf.isa_hint,
        "site": asdict(leaf.site) if leaf.site else None,
        "rooftop": {
            "stub": leaf.rooftop_stub,
            "total": leaf.rooftop_total,
            "terms": [asdict(t) for t in leaf.rooftop_terms],
        },
        "ptoas_pick": leaf.ptoas_pick,
    }
