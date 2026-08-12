#!/usr/bin/env python3
"""Offline layout-algebra cost scorer (Output A2 / B1 / B2).

Scores locked catalog paths under TargetCaps. Supports:
  - R3/R9 quant stage-boundary paths
  - R1 scalar BRC vs vdup (MHC / P-BRC controls)
  - partial calibration from heatmaps/measured_anchors.json

Does NOT call CA/camodel — that remains the full A2 wire-up.

Usage:
  python3 cost_model.py
  python3 cost_model.py --json
  python3 cost_model.py --calibrate --write-caps ../target_caps_a5.partial.yaml
  python3 cost_model.py --caps ../target_caps_a5.partial.yaml --json \\
      > ../heatmaps/partial_ranking.json
"""

from __future__ import annotations

import argparse
import json
import sys
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import yaml  # type: ignore
except ImportError:
    yaml = None


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CAPS_PATH = ROOT / "target_caps_a5.yaml"
ANCHORS_PATH = ROOT / "heatmaps" / "measured_anchors.json"

DEFAULT_CAPS: dict[str, Any] = {
    "latency_cyc": {
        "norm_ld_st": 9,
        "arith_pipe_v": 7,
        "reduce_dup_pipe_v": 7,
        "vselr_permute": 28,
    },
    "slide_latency_cyc": {"vbrc": 10, "vcgmax": 15},
    "exu_shuffle_cost": {
        "vbrc": {"lat": 10, "slide_weight": 4.0},
        "vselr": {"lat": 28, "slide_weight": 4.0},
    },
    "oracle_hw": {
        "vgroup_bcast": {"mi_per_K": 1, "lat": 7},
        "vcgmax_bcast": {"mi_per_K": 1, "lat": 7},
    },
    "layout_score_weights": {
        "w_slide": 4.0,
        "w_ldst": 1.0,
        "w_live": 2.0,
        "w_vf": 44.0,
        "w_membar": 20.0,
        "w_ub": 0.5,
        "w_scalar_brc": 0.5,
        "w_vdup": 1.0,
        "tie_break": "spill_e2b",
    },
    "vf_split_penalty_cyc": 44,
}


@dataclass(frozen=True)
class PathCost:
    name: str
    mi: float
    score: float
    detail: str


def deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in overlay.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_caps(path: Path | None) -> dict[str, Any]:
    if path is None or not path.exists():
        return dict(DEFAULT_CAPS)
    if yaml is None:
        print("PyYAML not installed; using embedded defaults", file=sys.stderr)
        return dict(DEFAULT_CAPS)
    data = yaml.safe_load(path.read_text()) or {}
    return deep_merge(DEFAULT_CAPS, data)


def score_group_expand(
    caps: dict[str, Any], K: int, extra_vf: int = 0, pad_tax: float = 0.0
) -> list[PathCost]:
    """R3/R9 grouped Compact→Expand candidate catalog."""
    w = caps["layout_score_weights"]
    lat = caps["latency_cyc"]
    exu = caps["exu_shuffle_cost"]
    oracle = caps["oracle_hw"]

    paths: list[PathCost] = []

    mi_ub = 2.0 * K
    score_ub = w["w_ldst"] * (1.0 + pad_tax) * K + w["w_vf"] * extra_vf
    lat_ub = K * lat["norm_ld_st"]
    paths.append(
        PathCost(
            "ub_brc",
            mi_ub,
            score_ub,
            f"mi={mi_ub}, lat~{lat_ub}, extra_vf={extra_vf}, pad_tax={pad_tax}",
        )
    )

    mi_vbrc = 1.0 * K
    score_vbrc = w["w_slide"] * K
    lat_vbrc = K * exu["vbrc"]["lat"]
    paths.append(
        PathCost(
            "vbrc",
            mi_vbrc,
            score_vbrc,
            f"mi={mi_vbrc}, lat~{lat_vbrc}, slide_ops={K}",
        )
    )

    mi_vselr = 1.0 * K + 1.0
    score_vselr = w["w_slide"] * (K * exu["vselr"]["slide_weight"]) + w["w_live"] * 1.0
    lat_vselr = K * exu["vselr"]["lat"]
    paths.append(
        PathCost(
            "vselr",
            mi_vselr,
            score_vselr,
            f"mi={mi_vselr}, lat~{lat_vselr}, +index_vreg",
        )
    )

    mi_ob = oracle["vgroup_bcast"]["mi_per_K"] * K
    score_ob = (oracle["vgroup_bcast"]["lat"] / lat["arith_pipe_v"]) * K
    paths.append(
        PathCost(
            "oracle_vgroup_bcast",
            mi_ob,
            score_ob,
            f"mi={mi_ob}, lat~{K * oracle['vgroup_bcast']['lat']} (stub)",
        )
    )

    mi_of = oracle["vcgmax_bcast"]["mi_per_K"] * K
    score_of = (oracle["vcgmax_bcast"]["lat"] / lat["arith_pipe_v"]) * K
    score_of = max(0.0, score_of - w["w_ldst"] * 0.5 * K)
    paths.append(
        PathCost(
            "oracle_vcgmax_bcast",
            mi_of,
            score_of,
            f"mi={mi_of} fused, lat~{K * oracle['vcgmax_bcast']['lat']} (stub)",
        )
    )

    tie = w.get("tie_break", "spill_e2b")

    def sort_key(p: PathCost):
        prefer = 0 if (tie == "spill_e2b" and p.name == "ub_brc") else 1
        return (p.score, prefer, p.mi)

    return sorted(paths, key=sort_key)


def score_residency_witnesses(
    caps: dict[str, Any],
    witnesses: list[dict[str, Any]],
    *,
    K: int = 1,
) -> list[dict[str, Any]]:
    """Score auto-inference residency witnesses under TargetCaps.

    Soft model (v1):
      score ≈ expand_pipe_cost
            + w_vf * extra_vf
            + w_membar * N_boundary
            + w_live * max(0, vrf_live_tiles - 1)
    """
    w = caps["layout_score_weights"]
    exu = caps["exu_shuffle_cost"]
    rows: list[dict[str, Any]] = []
    for wit in witnesses:
        kind = (wit.get("expand_kind") or "none").lower()
        extra_vf = int(wit.get("extra_vf") or 0)
        n_boundary = int(wit.get("n_boundary") or 0)
        vrf_tiles = int(wit.get("vrf_live_tiles") or 1)
        status = wit.get("status") or "legal"
        applyable = bool(wit.get("applyable", True))

        if kind == "vbrc":
            base = w["w_slide"] * K
            detail = f"vbrc slide×{K}"
        elif kind == "vselr":
            base = w["w_slide"] * (K * exu["vselr"]["slide_weight"]) + w["w_live"]
            detail = f"vselr permute×{K}"
        elif kind in ("e2b", "brc", "ub_brc"):
            base = w["w_ldst"] * K
            detail = f"LSU expand ldst×{K}"
        else:
            base = 0.0
            detail = "no expand"

        score = (
            base
            + w["w_vf"] * extra_vf
            + w.get("w_membar", 20.0) * n_boundary
            + w["w_live"] * max(0, vrf_tiles - 1)
        )
        # Align with explorer cost_hints for KeepLive vbrc (historical 8.0).
        if kind == "vbrc" and extra_vf == 0 and n_boundary == 0:
            score = max(score, 8.0 * K)
        if kind == "vselr" and extra_vf == 0:
            score = max(score, 34.0 * K)
        if kind in ("e2b", "brc") and extra_vf == 0:
            score = max(score, 46.0 * K)

        if status != "legal" or not applyable:
            score = None  # ineligible for argmin

        rows.append(
            {
                "id": wit.get("id"),
                "score": score,
                "detail": (
                    f"{detail}, extra_vf={extra_vf}, N_boundary={n_boundary}, "
                    f"vrf_tiles={vrf_tiles}"
                ),
            }
        )
    return rows


def score_scalar_bcast(caps: dict[str, Any], K: int = 1) -> list[PathCost]:
    """R1 scalar broadcast: memory BRC vs vdup (MHC / P-BRC-01)."""
    w = caps["layout_score_weights"]
    lat = caps["latency_cyc"]
    paths = [
        PathCost(
            "scalar_brc_ld",
            1.0 * K,
            w.get("w_scalar_brc", 0.5) * K,
            f"mi={K}, lat~{K * lat['norm_ld_st']}, mem-resident BRC",
        ),
        PathCost(
            "scalar_vdup",
            1.0 * K,
            w.get("w_vdup", 1.0) * K,
            f"mi={K}, lat~{K * caps['latency_cyc']['arith_pipe_v']}, live scalar",
        ),
        # grouped oracle must not win scalar controls
        PathCost(
            "oracle_vgroup_bcast",
            1.0 * K,
            100.0 + K,  # penalize: illegal/irrelevant for pure scalar
            "illegal/irrelevant for scalar (not group) broadcast",
        ),
    ]
    return sorted(paths, key=lambda p: (p.score, p.mi))


def locked_cases() -> list[dict[str, Any]]:
    return [
        {
            "id": "per_token_cast_g8",
            "benchmark_id": "Q-VMI-01",
            "family": "group_expand",
            "mode": "per_token",
            "G": 8,
            "dtype": "bf16",
            "K": 2,
            "extra_vf": 1,
            "pad_tax": 0.0,
            "current_path": "ub_brc",
            "legal_paths": ["ub_brc", "vbrc", "vselr", "oracle_vgroup_bcast"],
        },
        {
            "id": "per_token_same_vf",
            "benchmark_id": "Q-VMI-01-same-vf-variant",
            "family": "group_expand",
            "mode": "per_token",
            "G": 8,
            "dtype": "bf16",
            "K": 2,
            "extra_vf": 0,
            "pad_tax": 0.0,
            "current_path": "ub_brc",
            "legal_paths": ["ub_brc", "vbrc", "vselr", "oracle_vgroup_bcast"],
        },
        {
            "id": "per_block_cast_g4",
            "benchmark_id": "Q-VMI-02",
            "family": "group_expand",
            "mode": "per_block",
            "G": 4,
            "dtype": "bf16",
            "K": 1,
            "extra_vf": 0,
            "pad_tax": 0.0,
            "current_path": "ub_brc",
            "legal_paths": ["ub_brc", "vbrc", "vselr", "oracle_vgroup_bcast"],
        },
        {
            "id": "cast_back_g8",
            "benchmark_id": "Q-VMI-03",
            "family": "group_expand",
            "mode": "cast_back",
            "G": 8,
            "dtype": "bf16",
            "K": 2,
            "extra_vf": 0,
            "pad_tax": 0.0,
            "current_path": "vbrc",
            "legal_paths": ["ub_brc", "vbrc", "vselr", "oracle_vgroup_bcast"],
        },
        {
            "id": "mhc_post_scalar_brc",
            "benchmark_id": "TK-MHC-01",
            "family": "scalar_bcast",
            "mode": "mhc_post",
            "G": 1,
            "dtype": "f32",
            "K": 1,
            "current_path": "scalar_brc_ld",
            "legal_paths": ["scalar_brc_ld", "scalar_vdup"],
        },
        {
            "id": "mhc_pre_apply_mix_scalar_brc",
            "benchmark_id": "TK-MHC-02",
            "family": "scalar_bcast",
            "mode": "mhc_pre_apply_mix",
            "G": 1,
            "dtype": "f32",
            "K": 1,
            "current_path": "scalar_brc_ld",
            "legal_paths": ["scalar_brc_ld", "scalar_vdup"],
        },
        {
            "id": "p_brc_01_scalar",
            "benchmark_id": "P-BRC-01",
            "family": "scalar_bcast",
            "mode": "scalar_add",
            "G": 1,
            "dtype": "f32",
            "K": 1,
            "current_path": "scalar_brc_ld",
            "legal_paths": ["scalar_brc_ld", "scalar_vdup"],
        },
    ]


def value_of_oracle(ranked: list[PathCost], current: str) -> dict[str, Any]:
    by = {p.name: p for p in ranked}
    if current not in by:
        return {}
    cur = by[current]
    out = {}
    for name in ("oracle_vgroup_bcast", "oracle_vcgmax_bcast"):
        if name not in by:
            out[name] = {"legal": False}
            continue
        o = by[name]
        # scalar family marks oracle as illegal via huge score / absent from legal
        out[name] = {
            "legal": True,
            "score_delta": round(cur.score - o.score, 3),
            "mi_delta": round(cur.mi - o.mi, 3),
            "wins": o.score < cur.score,
        }
    return out


def score_case(caps: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    if case["family"] == "scalar_bcast":
        ranked = score_scalar_bcast(caps, K=case.get("K", 1))
    else:
        ranked = score_group_expand(
            caps,
            K=case["K"],
            extra_vf=case.get("extra_vf", 0),
            pad_tax=case.get("pad_tax", 0.0),
        )
    ranked = [p for p in ranked if p.name in case["legal_paths"]]
    best = ranked[0]
    entry = {
        "case": case["id"],
        "benchmark_id": case["benchmark_id"],
        "family": case["family"],
        "mode": case["mode"],
        "G": case.get("G"),
        "K": case.get("K"),
        "current_path": case["current_path"],
        "best_seed_path": best.name,
        "best_score": best.score,
        "ranking": [
            {
                "name": p.name,
                "score": round(p.score, 3),
                "mi": p.mi,
                "detail": p.detail,
            }
            for p in ranked
        ],
        "oracle_value_vs_current": value_of_oracle(ranked, case["current_path"]),
    }
    return entry


def load_anchors(path: Path = ANCHORS_PATH) -> dict[str, Any]:
    if not path.exists():
        return {"anchors": [], "calibration_rules": []}
    return json.loads(path.read_text())


def apply_partial_calibration(seed_caps: dict[str, Any], anchors_doc: dict[str, Any]) -> dict[str, Any]:
    """Derive partial TargetCaps from on-disk anchors (no CA path variants yet)."""
    caps = deepcopy(seed_caps)
    caps["calibration"] = "partial"
    caps["revision"] = "partial-2026-08-08"
    caps["calibration_notes"] = []

    # Ensure scalar weights exist (seed yaml may omit them).
    w = caps.setdefault("layout_score_weights", {})
    w.setdefault("w_scalar_brc", 0.5)
    w.setdefault("w_vdup", 1.0)

    by_id = {a["id"]: a for a in anchors_doc.get("anchors", [])}

    # Prefer BRC over vdup when MHC/P-BRC show ASC parity on BRC.
    if by_id.get("TK-MHC-01", {}).get("value", 0) >= 0.98:
        w["w_scalar_brc"] = 0.5
        w["w_vdup"] = 1.0
        caps["calibration_notes"].append(
            "TK-MHC-01 near ASC → keep w_scalar_brc < w_vdup for mem-resident scalars"
        )

    # Keep w_vf: near-ASC per_token does not falsify split tax.
    if "Q-VMI-01" in by_id:
        caps["calibration_notes"].append(
            f"Q-VMI-01 ASC/VMI={by_id['Q-VMI-01']['value']} near parity; keep w_vf={w.get('w_vf')}"
        )

    # Same-VF ub_brc remains cheap.
    if by_id.get("Q-VMI-02", {}).get("value", 0) >= 0.98:
        caps["calibration_notes"].append(
            "Q-VMI-02 near ASC on same-VF ub_brc → do not inflate w_ldst"
        )

    # Cast-back: SW E2B preference flag for B2.
    if "Q-VMI-03" in by_id:
        caps["sw_preferences"] = {
            "cast_back": "compiler_e2b_before_new_hw",
            "anchor_ratio": by_id["Q-VMI-03"]["value"],
        }
        caps["calibration_notes"].append(
            "Q-VMI-03 competitive with vbrc → P0-SW compiler E2B before ISA"
        )

    # Exclude MHC stack from HW value.
    if by_id.get("TK-MHC-03", {}).get("value", 1) < 0.5:
        caps["exclude_from_hw_value"] = ["TK-MHC-03"]
        caps["calibration_notes"].append(
            "TK-MHC-03 ~0.3× ASC excluded from grouped-bcast HW value"
        )

    # Packing schedule note for MoE.
    if "TK-MOE-02" in by_id and "TK-MOE-01" in by_id:
        caps["packing_anchors"] = {
            "topk_g1_ratio": by_id["TK-MOE-01"]["value"],
            "topk_g2_ratio": by_id["TK-MOE-02"]["value"],
            "g2_over_g1": round(
                by_id["TK-MOE-02"]["value"] / by_id["TK-MOE-01"]["value"], 3
            ),
        }
        caps["calibration_notes"].append(
            "TK-MOE g2/g1 packing win is schedule, not Compact↔Expand morph"
        )

    # Negative reduce anchor.
    if by_id.get("P-RED-01", {}).get("value", 0) > 100:
        caps["calibration_notes"].append(
            "P-RED-01 +352% keeps direct group-reduce as morph priority (not fused bcast)"
        )

    for rule in anchors_doc.get("calibration_rules", []):
        adj = rule.get("adjust")
        if not adj:
            continue
        for dotted, val in adj.items():
            parts = dotted.split(".")
            node = caps
            for p in parts[:-1]:
                node = node.setdefault(p, {})
            node[parts[-1]] = val

    return caps


def residual_checks(report: list[dict[str, Any]], anchors_doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Soft consistency checks: predicted winner vs measured narrative."""
    by_case = {e["benchmark_id"]: e for e in report}
    by_anchor = {a["id"]: a for a in anchors_doc.get("anchors", [])}
    checks = []

    def add(bid: str, ok: bool, detail: str):
        checks.append({"benchmark_id": bid, "ok": ok, "detail": detail})

    if "TK-MHC-01" in by_case:
        e = by_case["TK-MHC-01"]
        add(
            "TK-MHC-01",
            e["best_seed_path"] == "scalar_brc_ld",
            f"best={e['best_seed_path']} (want scalar_brc_ld; ASC ratio={by_anchor.get('TK-MHC-01', {}).get('value')})",
        )
    if "Q-VMI-01" in by_case:
        e = by_case["Q-VMI-01"]
        ov = e["oracle_value_vs_current"].get("oracle_vgroup_bcast", {})
        add(
            "Q-VMI-01",
            bool(ov.get("wins")),
            f"vgroup_bcast wins={ov.get('wins')} delta={ov.get('score_delta')} (split-heavy)",
        )
    if "Q-VMI-02" in by_case:
        e = by_case["Q-VMI-02"]
        ov = e["oracle_value_vs_current"].get("oracle_vgroup_bcast", {})
        add(
            "Q-VMI-02",
            e["best_seed_path"] in ("ub_brc", "oracle_vgroup_bcast")
            and (ov.get("score_delta", 0) <= 2),
            f"same-VF: best={e['best_seed_path']} oracle_delta={ov.get('score_delta')} (want small HW uplift)",
        )
    if "Q-VMI-03" in by_case:
        e = by_case["Q-VMI-03"]
        ov = e["oracle_value_vs_current"].get("oracle_vgroup_bcast", {})
        add(
            "Q-VMI-03",
            bool(ov.get("wins")),
            f"cast_back oracle wins={ov.get('wins')} but SW E2B preferred before HW",
        )
    if "P-BRC-01" in by_case:
        e = by_case["P-BRC-01"]
        add(
            "P-BRC-01",
            e["best_seed_path"] == "scalar_brc_ld",
            f"scalar control best={e['best_seed_path']}",
        )
    return checks


def write_caps_yaml(caps: dict[str, Any], path: Path) -> None:
    # Drop non-yaml-friendly nested defaults noise; write a clean overlay-friendly file.
    if yaml is None:
        path.write_text(json.dumps(caps, indent=2))
        return
    path.write_text(
        yaml.safe_dump(caps, sort_keys=False, default_flow_style=False)
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--caps", type=Path, default=DEFAULT_CAPS_PATH)
    ap.add_argument("--json", action="store_true")
    ap.add_argument(
        "--calibrate",
        action="store_true",
        help="Apply partial calibration from measured_anchors.json",
    )
    ap.add_argument(
        "--write-caps",
        type=Path,
        default=None,
        help="Write calibrated caps YAML (use with --calibrate)",
    )
    ap.add_argument(
        "--write-residuals",
        type=Path,
        default=None,
        help="Write residual check JSON",
    )
    args = ap.parse_args()

    caps = load_caps(args.caps)
    anchors = load_anchors()
    if args.calibrate:
        caps = apply_partial_calibration(caps, anchors)
        if args.write_caps:
            write_caps_yaml(caps, args.write_caps)
            print(f"wrote partial caps → {args.write_caps}", file=sys.stderr)

    report = [score_case(caps, c) for c in locked_cases()]
    residuals = residual_checks(report, anchors)
    payload = {
        "calibration": caps.get("calibration", "pre-ca"),
        "revision": caps.get("revision", "seed"),
        "cases": report,
        "residuals": residuals,
        "calibration_notes": caps.get("calibration_notes", []),
        "sw_preferences": caps.get("sw_preferences", {}),
        "exclude_from_hw_value": caps.get("exclude_from_hw_value", []),
        "packing_anchors": caps.get("packing_anchors", {}),
    }

    if args.write_residuals:
        args.write_residuals.write_text(json.dumps(payload, indent=2))
        print(f"wrote residuals → {args.write_residuals}", file=sys.stderr)

    if args.json:
        print(json.dumps(payload if args.calibrate else report, indent=2))
    else:
        cal = caps.get("calibration", "pre-ca")
        print(f"# Layout algebra cost model — {cal}\n")
        for e in report:
            print(
                f"## {e['case']}  (G={e['G']}, K={e['K']}, current={e['current_path']})"
            )
            print(f"best={e['best_seed_path']} score={e['best_score']}")
            for r in e["ranking"]:
                mark = " <-- current" if r["name"] == e["current_path"] else ""
                print(
                    f"  {r['score']:8.3f}  {r['name']:22s}  mi={r['mi']}{mark}"
                )
            if e["oracle_value_vs_current"]:
                print("  oracle value vs current:")
                for k, v in e["oracle_value_vs_current"].items():
                    if not v.get("legal"):
                        print(f"    {k}: illegal for this logical graph")
                    else:
                        print(
                            f"    {k}: score_delta={v['score_delta']} "
                            f"mi_delta={v['mi_delta']} wins={v['wins']}"
                        )
            print()
        if residuals:
            print("# Residual checks vs measured anchors\n")
            for c in residuals:
                flag = "OK" if c["ok"] else "FAIL"
                print(f"  [{flag}] {c['benchmark_id']}: {c['detail']}")
            print()
        for note in caps.get("calibration_notes", []):
            print(f"note: {note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
