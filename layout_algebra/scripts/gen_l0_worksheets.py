#!/usr/bin/env python3
"""Generate L0 proof worksheets for locked benchmark IDs.

Fills Validity / Legal set / Min-cost from L1 + L2 offline fits when present.
Measured stays empty until device msprof lands.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATRIX = ROOT / "verification_matrix.json"
L1_FIT = ROOT / "heatmaps" / "l1_fit.json"
L1_JSONL = ROOT / "heatmaps" / "l1_variants.jsonl"
PATH_JSONL = ROOT / "heatmaps" / "path_variants.jsonl"
OUT = ROOT / "proof_worksheets.md"

RULES_BY_PREFIX = {
    "Q-CI-PT": ["R0", "R1", "R5"],
    "Q-CI-CAST": ["R5", "R6"],
    "Q-VMI": ["R2", "R3", "R5", "R9"],
    "TK-MHC": ["R0", "R1"],
    "TK-MOE": ["R0"],
    "TK-SWI": ["R0", "R5"],
    "P-BRC": ["R1", "R3"],
    "P-RED": ["R2", "R6"],
    "P-QUANT": ["R2", "R4", "R5"],
    "P-INT": ["R4"],
    "P-PACK": ["R5", "R6"],
    "P-GATH": ["R7"],
    "P-NZ": ["R8"],
    "P-ID": ["R0"],
}


def guess_rules(bid: str) -> list[str]:
    if bid.startswith("Q-CI-CAST"):
        return ["R5", "R6"]
    for pref, rules in RULES_BY_PREFIX.items():
        if bid.startswith(pref):
            return rules
    return ["TBD"]


def expand_ids(doc: dict) -> list[str]:
    ids = []
    for group in doc["L0_locked_ids"].values():
        for x in group:
            if "CAST" in x and "*" in x:
                for i in range(16):
                    ids.append(f"Q-CI-CAST-{i:02d}")
            else:
                ids.append(x)
    return ids


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def parse_best(detail: str) -> str | None:
    m = re.search(r"best=([^@\s]+)", detail)
    return m.group(1) if m else None


def index_l1(claims: list[dict], rows: list[dict]) -> dict[str, dict]:
    """bid -> {rules, legal, best, claims_ok}."""
    by_bid: dict[str, dict] = {}
    paths_by = defaultdict(set)
    for r in rows:
        bid = r.get("benchmark_id")
        path = r.get("variant") or r.get("path") or r.get("candidate")
        if bid and path:
            paths_by[bid].add(path)

    for c in claims:
        bid = c["benchmark_id"]
        slot = by_bid.setdefault(
            bid,
            {
                "rules": set(),
                "legal": set(paths_by.get(bid, ())),
                "bests": [],
                "ok": True,
            },
        )
        slot["rules"].add(c["rule"])
        best = parse_best(c.get("detail", ""))
        if best:
            slot["bests"].append(f"{c['rule']}:{best}")
            slot["legal"].add(best)
        slot["ok"] = slot["ok"] and bool(c.get("ok"))
    return by_bid


def index_l2(rows: list[dict]) -> dict[str, dict]:
    by_bid: dict[str, dict] = {}
    for r in rows:
        bid = r.get("benchmark_id")
        if not bid:
            continue
        slot = by_bid.setdefault(bid, {"paths": set(), "best": None, "n": 0})
        path = r.get("path")
        if path:
            slot["paths"].add(path)
        slot["n"] += 1
        cm = r.get("cost_model") or {}
        if cm.get("best_path"):
            # keep last; ranks stable under soft caps
            slot["best"] = cm["best_path"]
    return by_bid


def main() -> None:
    doc = json.loads(MATRIX.read_text())
    ids = expand_ids(doc)
    l1_fit = json.loads(L1_FIT.read_text()) if L1_FIT.exists() else {"claims": []}
    l1_idx = index_l1(l1_fit.get("claims", []), load_jsonl(L1_JSONL))
    l2_idx = index_l2(load_jsonl(PATH_JSONL))

    lines = [
        "# L0 proof worksheets",
        "",
        "Auto-generated from locked IDs + offline L1/L2 fits.",
        "Measured CA/msprof fields stay empty until an Ascend NPU host is available.",
        "",
        f"Count: **{len(ids)}** locked IDs (CAST expanded to 16 dtype pairs).",
        "",
        "| ID | Rules | Validity | Legal set | Min-cost claim | Measured | Status |",
        "|----|-------|----------|-----------|----------------|----------|--------|",
    ]

    n_partial = 0
    n_stub = 0
    for bid in ids:
        rules = guess_rules(bid)
        l1 = l1_idx.get(bid)
        l2 = l2_idx.get(bid)

        validity = "TBD"
        legal = "TBD"
        claim = "TBD"
        status = "stub"

        if l1 or l2:
            legal_set: list[str] = []
            if l1:
                validity = "offline_ok" if l1["ok"] else "offline_fail"
                legal_set = sorted(l1["legal"])
                claim = "; ".join(l1["bests"][:3]) if l1["bests"] else "TBD"
            else:
                validity = "L2_offline_ok"
                claim = "TBD"
            if l2:
                legal_set = sorted(set(legal_set) | set(l2["paths"]))
                if l1 and l1["ok"]:
                    validity = "L1+L2_offline_ok"
                elif not l1:
                    validity = "L2_offline_ok"
                if l2.get("best"):
                    claim = (
                        f"{claim}; L2:`{l2['best']}`"
                        if claim != "TBD"
                        else f"L2 best=`{l2['best']}`"
                    )
            legal = ", ".join(f"`{p}`" for p in legal_set[:6])
            if len(legal_set) > 6:
                legal += f" (+{len(legal_set) - 6})"
            status = "offline_partial"
            n_partial += 1
        elif bid.startswith("Q-CI-CAST"):
            # family covered by R5+R6 pack matrix; individual dtype pairs share claim
            pack = l1_idx.get("P-PACK-01")
            if pack:
                validity = "family_via_R5R6"
                claim = "see P-PACK-01..04 / CAST CI"
                legal = "pack/part candidates (shared)"
                status = "offline_partial"
                n_partial += 1
            else:
                n_stub += 1
        else:
            n_stub += 1

        # Prefer explicit algebra rules from fit when present
        if l1 and l1["rules"]:
            rules = sorted(l1["rules"], key=lambda r: (len(r), r))

        lines.append(
            f"| `{bid}` | {','.join(rules)} | {validity} | {legal} | {claim} | — | {status} |"
        )

    lines += [
        "",
        f"Summary: **{n_partial}** offline_partial, **{n_stub}** stub "
        f"(await L1 coverage or device).",
        "",
        "## Fill protocol",
        "",
        "For each ID (from `benchmark_catalog.md` §7):",
        "",
        "1. Logical graph G_b",
        "2. AcceptedLayouts intersection",
        "3. Legal(b) under TargetCaps",
        "4. Validity proof sketch",
        "5. argmin cost among Legal(b); attach CA/msprof rank",
        "",
        "Related: L1 [`heatmaps/l1_fit.json`](heatmaps/l1_fit.json),",
        "L2 [`heatmaps/path_variants.jsonl`](heatmaps/path_variants.jsonl).",
        "Env block: [`heatmaps/hard_calibration_blocked.md`](heatmaps/hard_calibration_blocked.md).",
        "",
    ]
    OUT.write_text("\n".join(lines) + "\n")
    print(f"wrote {OUT} ({len(ids)} ids; partial={n_partial} stub={n_stub})")


if __name__ == "__main__":
    main()
