"""L0 locked benchmark IDs for the Explorer picker.

Source of truth: ``layout_algebra/verification_matrix.json`` → ``L0_locked_ids``,
expanded the same way as ``scripts/gen_l0_worksheets.py`` (CAST* → 16 dtype
pairs). This is the L0 locked catalog (57 IDs), **not** Lok's 31 pto-vmi
demo families (see ``pto_vmi_demos.py`` / ``docs/demo_kernels.md``).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LAYOUT_ROOT = Path(__file__).resolve().parents[2]
MATRIX = LAYOUT_ROOT / "verification_matrix.json"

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

FAMILY_BY_PREFIX = {
    "Q-CI-CAST": "quant-ci-cast",
    "Q-CI-PT": "quant-ci",
    "Q-VMI": "quant",
    "TK-MHC": "mhc",
    "TK-MOE": "moe",
    "TK-SWI": "swiglu",
    "P-BRC": "broadcast",
    "P-RED": "reduce",
    "P-QUANT": "quant-dsl",
    "P-INT": "intlv",
    "P-PACK": "pack",
    "P-GATH": "gather",
    "P-NZ": "nz",
    "P-ID": "identity",
}


def load_matrix() -> dict[str, Any]:
    return json.loads(MATRIX.read_text())


def expand_l0_ids(doc: dict[str, Any] | None = None) -> list[str]:
    """Same expansion as ``gen_l0_worksheets.expand_ids`` — do not invent IDs."""
    src = doc if doc is not None else load_matrix()
    ids: list[str] = []
    for group in src["L0_locked_ids"].values():
        for x in group:
            if "CAST" in x and "*" in x:
                for i in range(16):
                    ids.append(f"Q-CI-CAST-{i:02d}")
            else:
                ids.append(x)
    return ids


def guess_rules(bid: str) -> list[str]:
    if bid.startswith("Q-CI-CAST"):
        return ["R5", "R6"]
    for pref, rules in RULES_BY_PREFIX.items():
        if bid.startswith(pref):
            return rules
    return ["TBD"]


def guess_family(bid: str) -> str:
    if bid.startswith("Q-CI-CAST"):
        return FAMILY_BY_PREFIX["Q-CI-CAST"]
    for pref, family in FAMILY_BY_PREFIX.items():
        if bid.startswith(pref):
            return family
    return "l0"


def is_l0_id(pattern_id: str) -> bool:
    return pattern_id in set(expand_l0_ids())


def l0_stub_pattern(pattern_id: str) -> dict[str, Any] | None:
    """Catalog row for an L0 ID that is not in gallery ``patterns.json``."""
    if not is_l0_id(pattern_id):
        return None
    family = guess_family(pattern_id)
    return {
        "id": pattern_id,
        "title": f"L0 locked · {family}",
        "rules": guess_rules(pattern_id),
        "family": family,
        "dtype": "f32",
        "G": 8,
        "logical_ir": "",
        "layout_space": "L0 locked / fixture missing",
        "paths": [],
        "dsl_source": "",
        "source_kind": "l0_locked",
        "fixture_missing": True,
    }
